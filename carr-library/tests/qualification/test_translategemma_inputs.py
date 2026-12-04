"""Finite data-only contracts for the exact TranslateGemma input admission helper.

No HTTP request, model import, native execution or optional test framework is used.
Synthetic GGUF fixtures retain the full required vocabulary cardinality.
"""
from contextlib import contextmanager
from email.message import Message
import hashlib
import importlib.util
import io
from pathlib import Path
import stat
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import Request
import zipfile

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "_translategemma_inputs_contracts", ROOT / "scripts/qualification/translategemma12/translategemma_inputs.py")
q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def header_values(rows):
    value = Message()
    for name, text in rows:
        value[name] = str(text)
    return value


class Response:
    def __init__(self, raw, *, status=200, headers=(), url=q.MODEL_URL,
                 after_read=None, after_close=None, error=None):
        self.raw, self.offset = raw, 0
        self.status, self.headers, self.url = status, header_values(headers), url
        self.after_read, self.after_close = after_read, after_close
        self.error, self.closed = error, False
        self.read_sizes = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True
        if self.after_close is not None:
            self.after_close()

    def geturl(self):
        return self.url

    def read(self, amount):
        self.read_sizes.append(amount)
        if self.error is not None:
            raise self.error
        value = self.raw[self.offset:self.offset + amount]
        self.offset += len(value)
        if self.after_read is not None and value:
            self.after_read()
        return value


class Transport:
    def __init__(self, response, error=None):
        self.response, self.error, self.calls = response, error, []

    def open(self, request, *, timeout):
        self.calls.append((request, timeout))
        if self.error is not None:
            raise self.error
        return self.response


@contextmanager
def finite_transfer(root, payload=b"exact synthetic fixed input bytes", *, response=None,
                    prefix_bytes=8, disk=None):
    model = dict(q.MODEL, bytes=len(payload))
    model_row = dict(file="fixture.gguf", bytes=len(payload), sha256=sha(payload), url=q.MODEL_URL)
    native_row = dict(file="fixture.zip", bytes=len(payload), sha256=sha(payload), url=q.NATIVE_URL)
    clock = SimpleNamespace(now=100.0)
    clock.monotonic = lambda: clock.now
    disk_call = disk or (lambda path: SimpleNamespace(free=10**12))
    response = response or Response(payload, headers=[("Content-Length", len(payload))])
    transport = Transport(response)
    with patch.object(q, "MODEL", model), patch.object(q, "MODEL_ROW", model_row), \
            patch.object(q, "NATIVE_ROW", native_row), patch.object(q, "HEADER_LIMIT", prefix_bytes), \
            patch.object(q, "time", clock), \
            patch.object(q, "shutil", SimpleNamespace(disk_usage=disk_call)), \
            patch.object(q, "opener", side_effect=AssertionError("No real network is permitted")):
        yield SimpleNamespace(path=Path(root) / "new-input", row=model_row, native=native_row,
                              response=response, transport=transport, clock=clock, payload=payload)


def gguf_string(value):
    raw = value.encode("utf-8")
    return struct.pack("<Q", len(raw)) + raw


def gguf_value(kind, value):
    if kind == 8:
        return gguf_string(value)
    if kind == 9:
        subtype, entries = value
        return struct.pack("<IQ", subtype, len(entries)) + b"".join(
            gguf_value(subtype, entry) for entry in entries)
    return struct.pack(q.Header._SCALARS[kind], value)


def gguf_entry(name, kind, value):
    return gguf_string(name) + struct.pack("<I", kind) + gguf_value(kind, value)


def native_pe(machine=0x8664):
    raw = bytearray(128)
    raw[:2] = b"MZ"
    struct.pack_into("<I", raw, 0x3c, 64)
    raw[64:68] = b"PE\0\0"
    struct.pack_into("<H", raw, 68, machine)
    raw[80:] = bytes(range(48))
    return bytes(raw)


def native_zip(rows=None, *, compression=zipfile.ZIP_STORED):
    rows = rows or [("llama-server.exe", native_pe(), stat.S_IFREG | 0o644),
                    ("ggml.dll", native_pe(), stat.S_IFREG | 0o644),
                    ("LICENSE.txt", b"synthetic license bytes", stat.S_IFREG | 0o644)]
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=compression) as archive:
        for name, raw, mode in rows:
            info = zipfile.ZipInfo(name)
            # Preserve the requested wire name on every host; ZipInfo otherwise
            # rewrites Windows backslashes and truncates NUL before serializing.
            info.filename = name
            info.create_system = 3
            info.external_attr = mode << 16
            info.compress_type = compression
            archive.writestr(info, raw)
    return output.getvalue()


class TranslateGemmaInputContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tokens = ["synthetic"] * 262208
        cls.control_ids = {"<bos>": 2, "<eos>": 1, "<start_of_turn>": 105,
            "<end_of_turn>": 106, "<start_of_image>": 255999, "<end_of_image>": 256000}
        for text, number in cls.control_ids.items():
            cls.tokens[number] = text
        cls.template = ("{{ bos_token }}<start_of_turn>user\n"
            "{{ source_lang_code }} {{ target_lang_code }} {{ messages[0]['content'] }}"
            "<end_of_turn>\n{% if add_generation_prompt %}<start_of_turn>model\n{% endif %}")
        cls.scores = [-1000.0] * 262208
        values = [
            ("general.architecture", 8, "gemma3"),
            ("general.file_type", 4, 18),
            ("gemma3.block_count", 4, 48),
            ("gemma3.embedding_length", 4, 3840),
            ("gemma3.attention.head_count", 4, 16),
            ("gemma3.attention.head_count_kv", 4, 8),
            ("gemma3.attention.key_length", 4, 256),
            ("gemma3.attention.value_length", 4, 256),
            ("gemma3.attention.sliding_window", 4, 1024),
            ("gemma3.context_length", 4, 131072),
            ("tokenizer.ggml.model", 8, "llama"),
            ("tokenizer.ggml.bos_token_id", 4, 2),
            ("tokenizer.ggml.eos_token_id", 4, 1),
            ("tokenizer.ggml.add_bos_token", 7, True),
            ("tokenizer.ggml.add_eos_token", 7, False),
            ("tokenizer.chat_template", 8, cls.template),
            ("tokenizer.ggml.tokens", 9, (8, cls.tokens)),
            ("tokenizer.ggml.scores", 9, (6, cls.scores)),
        ]
        cls.entries = {name: gguf_entry(name, kind, value) for name, kind, value in values}

    def setUp(self):
        # Only finite fixture identities are admitted here; production pins stay
        # frozen. Parser, framing and complete-hash comparison bodies are real.
        self.fixture = self.gguf()
        for name, value in (("METADATA_BYTES", len(self.fixture)),
                            ("METADATA_SHA256", sha(self.fixture)),
                            ("TEMPLATE_SHA256", sha(self.template.encode("utf-8")))):
            guard = patch.object(q, name, value)
            guard.start()
            self.addCleanup(guard.stop)

    def gguf(self, changes=None, *, missing=(), duplicate=None, suffix=b""):
        entries = dict(self.entries)
        for name in missing:
            entries.pop(name)
        for name, (kind, value) in (changes or {}).items():
            entries[name] = gguf_entry(name, kind, value)
        parts = list(entries.values())
        if duplicate is not None:
            parts.append(entries[duplicate])
        return b"GGUF" + struct.pack("<IQQ", 3, 1, len(parts)) + b"".join(parts) + suffix

    def test_full_transfer_rechecks_real_bytes_and_has_no_credentials(self):
        for with_length in (True, False):
            with self.subTest(with_length=with_length), tempfile.TemporaryDirectory() as root:
                payload = b"complete finite asset"
                response = Response(payload, headers=[("Content-Length", len(payload))] if with_length else [])
                with finite_transfer(root, payload, response=response) as case:
                    result = q.transfer(case.row, case.path, transport=case.transport)
                    self.assertEqual(case.path.read_bytes(), payload)
                    self.assertEqual(result, dict(bytes=len(payload), sha256=sha(payload),
                        scope="complete_pinned_asset", complete_model_verified=True))
                    request, timeout = case.transport.calls[0]
                    self.assertEqual(request.full_url, q.MODEL_URL)
                    self.assertEqual(request.get_method(), "GET")
                    self.assertIsNone(request.get_header("Authorization"))
                    self.assertEqual(request.get_header("Accept-encoding"), "identity")
                    self.assertIsNone(request.get_header("Range"))
                    self.assertEqual(timeout, 30)
                    self.assertTrue(response.closed)
                    self.assertTrue(all(0 < size <= 1024**2 for size in response.read_sizes))

    def test_prefix_has_exact_range_and_does_not_claim_complete_model(self):
        with tempfile.TemporaryDirectory() as root:
            payload = b"0123456789abcdef"
            response = Response(payload[:8], status=206,
                headers=[("Content-Length", 8), ("Content-Range", "bytes 0-7/16")])
            with finite_transfer(root, payload, response=response) as case:
                result = q.transfer(case.row, case.path, prefix=True, seconds=300,
                                    transport=case.transport)
                self.assertEqual(case.path.read_bytes(), payload[:8])
                self.assertEqual(result["sha256"], sha(payload[:8]))
                self.assertEqual(result["scope"], "bounded_header_prefix")
                self.assertIs(result["complete_model_verified"], False)
                self.assertEqual(case.transport.calls[0][0].get_header("Range"), "bytes=0-7")
                self.assertTrue(response.closed)

    def test_full_transfer_rejects_status_encoding_and_ambiguous_framing(self):
        payload = b"finite frame"
        failures = [
            (206, []),
            (200, [("Content-Encoding", "gzip")]),
            (200, [("Content-Encoding", "identity"), ("Content-Encoding", "identity")]),
            (200, [("Content-Length", len(payload)), ("Content-Length", len(payload))]),
            (200, [("Content-Length", len(payload) - 1)]),
            (200, [("Content-Length", "+" + str(len(payload)))]),
            (200, [("Content-Range", "bytes 0-11/12")]),
        ]
        for status, headers in failures:
            with self.subTest(status=status, headers=headers), tempfile.TemporaryDirectory() as root:
                response = Response(payload, status=status, headers=headers)
                with finite_transfer(root, payload, response=response) as case:
                    with self.assertRaisesRegex(RuntimeError, "Pinned input transfer failed: ValueError"):
                        q.transfer(case.row, case.path, transport=case.transport)
                    self.assertFalse(case.path.exists())
                    self.assertTrue(response.closed)

    def test_prefix_requires_the_exact_total_and_range(self):
        for status, content_range in ((200, "bytes 0-7/16"), (206, None),
                                      (206, "bytes 1-8/16"), (206, "bytes 0-7/17")):
            with self.subTest(status=status, range=content_range), tempfile.TemporaryDirectory() as root:
                headers = [("Content-Length", 8)]
                if content_range is not None:
                    headers.append(("Content-Range", content_range))
                response = Response(b"01234567", status=status, headers=headers)
                with finite_transfer(root, b"0123456789abcdef", response=response) as case:
                    with self.assertRaises(RuntimeError):
                        q.transfer(case.row, case.path, prefix=True, transport=case.transport)
                    self.assertFalse(case.path.exists())
                    self.assertTrue(response.closed)

    def test_complete_transfer_rejects_equal_length_tamper_truncation_and_growth(self):
        payload = b"pinned input"
        for body in (b"X" + payload[1:], payload[:-1], payload + b"X"):
            with self.subTest(body=body), tempfile.TemporaryDirectory() as root:
                response = Response(body)
                with finite_transfer(root, payload, response=response) as case:
                    with self.assertRaises(RuntimeError):
                        q.transfer(case.row, case.path, transport=case.transport)
                    self.assertFalse(case.path.exists())
                    self.assertTrue(response.closed)
                    self.assertEqual(list(Path(root).iterdir()), [])

    def test_signed_transport_errors_are_suppressed_and_owned_partial_is_removed(self):
        secret = "https://release-assets.githubusercontent.com/object?sig=PRIVATE_SIGNED_VALUE"
        for error in (URLError(secret), HTTPError(secret, 403, secret, {}, None)):
            with self.subTest(error=type(error).__name__), tempfile.TemporaryDirectory() as root:
                response = Response(b"", error=error)
                with finite_transfer(root, response=response) as case:
                    with self.assertRaises(RuntimeError) as observed:
                        q.transfer(case.row, case.path, transport=case.transport)
                    self.assertNotIn("PRIVATE_SIGNED_VALUE", str(observed.exception))
                    self.assertNotIn("https://", str(observed.exception))
                    self.assertTrue(observed.exception.__suppress_context__)
                    self.assertIsNone(observed.exception.__cause__)
                    self.assertFalse(case.path.exists())
                    self.assertTrue(response.closed)

    def test_cancellation_before_and_during_transfer_preserves_owned_cleanup(self):
        for immediate in (True, False):
            with self.subTest(immediate=immediate), tempfile.TemporaryDirectory() as root:
                state = SimpleNamespace(cancelled=immediate)
                response = Response(b"exact synthetic fixed input bytes",
                                    after_read=lambda: setattr(state, "cancelled", True))
                with finite_transfer(root, response=response) as case:
                    with self.assertRaises(InterruptedError):
                        q.transfer(case.row, case.path, cancelled=lambda: state.cancelled,
                                   transport=case.transport)
                    self.assertFalse(case.path.exists())
                    self.assertEqual(len(case.transport.calls), 0 if immediate else 1)
                    if not immediate:
                        self.assertTrue(response.closed)

    def test_deadline_reserve_and_existing_path_are_not_reset_or_overwritten(self):
        with tempfile.TemporaryDirectory() as root, finite_transfer(root) as case:
            case.response.after_read = lambda: setattr(case.clock, "now", 103.0)
            with self.assertRaisesRegex(RuntimeError, "TimeoutError"):
                q.transfer(case.row, case.path, seconds=2, transport=case.transport)
            self.assertFalse(case.path.exists())
            self.assertTrue(case.response.closed)
        with tempfile.TemporaryDirectory() as root:
            calls = []
            def disk(path):
                calls.append(path)
                return SimpleNamespace(free=10**12 if len(calls) == 1 else q.RESERVE - 1)
            with finite_transfer(root, disk=disk) as case:
                with self.assertRaises(RuntimeError):
                    q.transfer(case.row, case.path, transport=case.transport)
                self.assertFalse(case.path.exists())
                self.assertTrue(case.response.closed)
        with tempfile.TemporaryDirectory() as root, finite_transfer(root) as case:
            case.path.write_bytes(b"unowned original")
            with self.assertRaisesRegex(ValueError, "destination already exists"):
                q.transfer(case.row, case.path, transport=case.transport)
            self.assertEqual(case.path.read_bytes(), b"unowned original")
            self.assertEqual(case.transport.calls, [])

    def test_failure_cleanup_does_not_remove_a_foreign_replacement(self):
        with tempfile.TemporaryDirectory() as root, finite_transfer(root) as case:
            moved = Path(root) / "our-open-file"
            state = SimpleNamespace(cancelled=False)
            def replace():
                case.path.rename(moved)
                case.path.write_bytes(b"foreign replacement")
                state.cancelled = True
            # The output descriptor is already closed when the HTTP context exits.
            # This makes the foreign-path replacement portable on Windows too.
            case.response.after_close = replace
            with self.assertRaises(InterruptedError):
                q.transfer(case.row, case.path, cancelled=lambda: state.cancelled,
                           transport=case.transport)
            self.assertEqual(case.path.read_bytes(), b"foreign replacement")
            self.assertTrue(moved.is_file())
            self.assertTrue(case.response.closed)

    def test_only_fixed_rows_finite_bounds_and_https_redirects_are_admitted(self):
        with tempfile.TemporaryDirectory() as root, finite_transfer(root) as case:
            for seconds in (True, 0, -1, float("nan"), float("inf"), 3601):
                with self.subTest(seconds=seconds), self.assertRaises(ValueError):
                    q.transfer(case.row, case.path, seconds=seconds, transport=case.transport)
            changed = dict(case.row, sha256="0" * 64)
            with self.assertRaisesRegex(ValueError, "Unreviewed"):
                q.transfer(changed, case.path, transport=case.transport)
            with self.assertRaisesRegex(ValueError, "Only the pinned model"):
                q.transfer(case.native, case.path, prefix=True, transport=case.transport)
            self.assertEqual(case.transport.calls, [])
        for url in ("http://huggingface.co/file", "https://evil.example/file",
                    "https://user:secret@huggingface.co/file", "https://huggingface.co:444/file",
                    "https://huggingface.co/file#fragment", "https://huggingface.co/file\n"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                q.authority(url)
        source = Request(q.MODEL_URL, headers={"Range": "bytes=0-7"}, method="GET")
        selected = "https://cas-bridge.xethub.hf.co/exact?sig=synthetic"
        redirected = q.Redirects().redirect_request(source, None, 302, "Found", {}, selected)
        self.assertEqual(redirected.full_url, selected)
        self.assertEqual(redirected.get_method(), "GET")
        self.assertEqual(redirected.get_header("Range"), "bytes=0-7")
        self.assertIsNone(redirected.get_header("Authorization"))
        with self.assertRaises(ValueError):
            q.Redirects().redirect_request(source, None, 302, "Found", {}, "https://evil.example/file")
        with self.assertRaises(ValueError):
            q.Redirects().redirect_request(Request(q.MODEL_URL, data=b"x", method="POST"),
                                          None, 302, "Found", {}, selected)

    def test_full_cardinality_gguf_metadata_is_bound_without_tensor_claim(self):
        raw = self.gguf(suffix=b"unexamined synthetic tensor suffix")
        stream = io.BytesIO(raw)
        result = q.inspect_gguf(stream)
        consumed = stream.tell()
        self.assertEqual(result["status"], "PASS_METADATA_STRUCTURE_ONLY")
        self.assertEqual(result["vocabulary_count"], 262208)
        self.assertEqual(result["control_tokens"], self.control_ids)
        self.assertEqual(result["template"], {
            "bytes": len(self.template.encode("utf-8")), "sha256": sha(self.template.encode("utf-8")),
            "text": self.template, "mentions_source_lang_code": True,
            "mentions_target_lang_code": True, "protocol_template_admitted": False})
        self.assertEqual(result["metadata_bytes"], consumed)
        self.assertEqual(result["metadata_sha256"], sha(raw[:consumed]))
        self.assertEqual(result["arrays"]["tokenizer.ggml.tokens"],
            {"count": 262208, "canonical_sha256": sha(q.encoded(self.tokens))})
        self.assertEqual(result["arrays"]["tokenizer.ggml.scores"],
            {"count": 262208, "canonical_sha256": sha(q.encoded(self.scores))})
        self.assertEqual(result["scalar_metadata"]["gemma3.context_length"], 131072)
        self.assertEqual(result["metadata_types"]["gemma3.attention.head_count_kv"], 4)
        self.assertIs(result["scalar_metadata"]["tokenizer.ggml.add_bos_token"], True)
        self.assertIs(result["scalar_metadata"]["tokenizer.ggml.add_eos_token"], False)
        self.assertIs(result["full_tensor_payload_verified"], False)
        self.assertEqual(stream.read(), b"unexamined synthetic tensor suffix")

    def test_gguf_missing_and_duplicate_critical_metadata_are_refused(self):
        for name in ("general.architecture", "tokenizer.chat_template", "tokenizer.ggml.tokens",
                     "tokenizer.ggml.scores", "gemma3.attention.head_count_kv"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                q.inspect_gguf(io.BytesIO(self.gguf(missing=(name,))))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            q.inspect_gguf(io.BytesIO(self.gguf(duplicate="general.architecture")))

    def test_gguf_template_dimensions_and_role_tokens_cannot_be_substituted(self):
        changes = [
            {"general.architecture": (8, "llama")},
            {"general.file_type": (4, 8)},
            {"gemma3.block_count": (4, 42)},
            {"gemma3.attention.head_count_kv": (9, (4, [8] * 48))},
            {"gemma3.attention.head_count_kv": (4, 1)},
            {"gemma3.attention.key_length": (4, 512)},
            {"gemma3.attention.value_length": (4, 512)},
            {"tokenizer.chat_template": (8, "a different prompt")},
            {"tokenizer.ggml.bos_token_id": (4, 1)},
            {"tokenizer.ggml.add_bos_token": (7, False)},
            {"tokenizer.ggml.add_eos_token": (7, True)},
            {"tokenizer.ggml.tokens": (9, (8, self.tokens[:-1]))},
            {"tokenizer.ggml.scores": (9, (6, []))},
            {"tokenizer.ggml.scores": (9, (6, [-1000.0]))},
            {"tokenizer.ggml.scores": (9, (4, [1, 2]))},
        ]
        changed_bos = list(self.tokens)
        changed_bos[2] = "<wrong-bos>"
        changes.append({"tokenizer.ggml.tokens": (9, (8, changed_bos))})
        duplicate_turn = list(self.tokens)
        duplicate_turn[0] = "<end_of_turn>"
        changes.append({"tokenizer.ggml.tokens": (9, (8, duplicate_turn))})
        missing_image = list(self.tokens)
        missing_image[self.control_ids["<end_of_image>"]] = "synthetic"
        changes.append({"tokenizer.ggml.tokens": (9, (8, missing_image))})
        for number, changed in enumerate(changes):
            with self.subTest(number=number), self.assertRaises(ValueError):
                q.inspect_gguf(io.BytesIO(self.gguf(changed)))

    def test_gguf_header_type_size_and_nonfinite_controls_are_strict(self):
        prefixes = [
            b"NOPE" + struct.pack("<IQQ", 3, 1, 1),
            b"GGUF" + struct.pack("<IQQ", 2, 1, 1),
            b"GGUF" + struct.pack("<IQQ", 3, 0, 1),
            b"GGUF" + struct.pack("<IQQ", 3, 1, 4097),
            self.gguf()[:-1],
        ]
        for number, raw in enumerate(prefixes):
            with self.subTest(number=number), self.assertRaises((ValueError, UnicodeError)):
                q.inspect_gguf(io.BytesIO(raw))
        for value in ((7, True), (6, 7.0)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                q.inspect_gguf(io.BytesIO(self.gguf({"general.file_type": value})))
        with self.assertRaisesRegex(ValueError, "Non-finite"):
            q.inspect_gguf(io.BytesIO(self.gguf({"synthetic.nan": (6, float("nan"))})))
        with self.assertRaises(ValueError):
            q.Header(io.BytesIO(b"\x02")).scalar(7)
        with self.assertRaises(ValueError):
            q.Header(io.BytesIO(struct.pack("<Q", 1024**2 + 1))).string()
        with patch.object(q, "HEADER_LIMIT", 32), self.assertRaises(ValueError):
            q.inspect_gguf(io.BytesIO(self.gguf()))

    def test_native_archive_rechecks_every_real_member_and_amd64_header(self):
        raw = native_zip()
        result = q.inspect_native(io.BytesIO(raw))
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["file_count"], 3)
        self.assertEqual(set(result["files"]), {"llama-server.exe", "ggml.dll", "LICENSE.txt"})
        self.assertEqual(result["files"]["llama-server.exe"],
            {"bytes": 128, "sha256": sha(native_pe()), "pe_machine": 0x8664})
        self.assertEqual(result["files"]["LICENSE.txt"],
            {"bytes": len(b"synthetic license bytes"), "sha256": sha(b"synthetic license bytes")})
        self.assertTrue(result["all_member_bytes_rechecked"])
        self.assertTrue(result["all_crc_checked"])
        self.assertEqual(result["native_execution"], "NOT_RUN")

    def test_native_crc_tamper_is_not_accepted_as_a_valid_member(self):
        raw = bytearray(native_zip())
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            info = archive.getinfo("llama-server.exe")
            offset = info.header_offset
        name_bytes, extra_bytes = struct.unpack_from("<HH", raw, offset + 26)
        raw[offset + 30 + name_bytes + extra_bytes + 100] ^= 1
        with self.assertRaises(zipfile.BadZipFile):
            q.inspect_native(io.BytesIO(raw))

    def test_native_paths_case_aliases_and_links_are_refused(self):
        for name in ("../evil", "/absolute", "a\\b", "a:b", "a/./b", "CON.txt",
                     "folder/LPT1", "trailing. ", "double//name", "a\x00b"):
            with self.subTest(name=name):
                raw = native_zip([
                    ("llama-server.exe", native_pe(), stat.S_IFREG | 0o644),
                    (name, b"x", stat.S_IFREG | 0o644)])
                with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                    entry = archive.infolist()[1]
                    self.assertEqual(entry.orig_filename, name)
                    name_size = struct.unpack_from("<H", raw, entry.header_offset + 26)[0]
                    start = entry.header_offset + 30
                    self.assertEqual(raw[start:start + name_size], name.encode("utf-8"))
                with self.assertRaises(ValueError):
                    q.inspect_native(io.BytesIO(raw))
        for name, mode in (("LLAMA-SERVER.EXE", stat.S_IFREG | 0o644),
                           ("linked.txt", stat.S_IFLNK | 0o777)):
            with self.subTest(name=name), self.assertRaises(ValueError):
                q.inspect_native(io.BytesIO(native_zip([
                    ("llama-server.exe", native_pe(), stat.S_IFREG | 0o644),
                    (name, b"target", mode)])))

    def test_native_pe_missing_server_and_inventory_expansion_bounds_are_strict(self):
        for raw in (b"not a PE", native_pe(0x14c), b"NZ" + native_pe()[2:]):
            with self.subTest(prefix=raw[:2]), self.assertRaises(ValueError):
                q.inspect_native(io.BytesIO(native_zip([
                    ("llama-server.exe", raw, stat.S_IFREG | 0o644)])))
        with self.assertRaises(ValueError):
            q.inspect_native(io.BytesIO(native_zip([("LICENSE.txt", b"x", stat.S_IFREG | 0o644)])))
        with patch.object(q, "MAX_ARCHIVE_FILES", 2), self.assertRaises(ValueError):
            q.inspect_native(io.BytesIO(native_zip()))
        with patch.object(q, "MAX_NATIVE_EXPANDED", 127), self.assertRaises(ValueError):
            q.inspect_native(io.BytesIO(native_zip()))
        with self.assertRaises(ValueError):
            q.inspect_native(io.BytesIO(native_zip([
                ("llama-server.exe", native_pe(), stat.S_IFREG | 0o644),
                ("compressed.txt", b"A" * 100000, stat.S_IFREG | 0o644)],
                compression=zipfile.ZIP_DEFLATED)))

    def test_capacity_measures_exact_free_ram_and_missing_vs_reused_disk(self):
        native_bytes = 1000
        required_memory = q.MODEL["bytes"] + q.KV_BYTES + q.SCRATCH_BYTES
        with tempfile.TemporaryDirectory() as root:
            results = []
            for missing in (True, False):
                disk = (q.MODEL["bytes"] if missing else 0) + 2 * native_bytes \
                    + q.NATIVE["archive_bytes"] + q.DISK_EXTRA
                with patch.object(q, "memory", return_value={
                        "total_memory_bytes": required_memory + 1, "free_memory_bytes": required_memory}), \
                        patch.object(q, "shutil", SimpleNamespace(
                            disk_usage=lambda path, disk=disk: SimpleNamespace(free=disk))):
                    result = q.capacity(Path(root), model_missing=missing,
                                        native_expanded_bytes=native_bytes)
                self.assertEqual(result["required_free_memory_bytes"], required_memory)
                self.assertEqual(result["required_free_disk_bytes"], disk)
                self.assertEqual(result["free_disk_bytes"], disk)
                self.assertEqual(result["context_tokens"], 4096)
                self.assertEqual(result["status"], "PASS")
                self.assertEqual(result["peak_memory"], "NOT_MEASURED")
                results.append(result)
            self.assertEqual(results[0]["required_free_disk_bytes"] -
                             results[1]["required_free_disk_bytes"], q.MODEL["bytes"])

    def test_capacity_refuses_invalid_integers_and_one_byte_short_resources(self):
        with tempfile.TemporaryDirectory() as root:
            with patch.object(q, "memory", side_effect=AssertionError("Invalid input must fail first")):
                for missing, expanded in ((1, 1), (True, True), (True, 0), (True, -1),
                                          (True, q.MAX_NATIVE_EXPANDED + 1)):
                    with self.subTest(missing=missing, expanded=expanded), self.assertRaises(ValueError):
                        q.capacity(Path(root), model_missing=missing, native_expanded_bytes=expanded)
            required_memory = q.MODEL["bytes"] + q.KV_BYTES + q.SCRATCH_BYTES
            required_disk = q.MODEL["bytes"] + 2 + q.NATIVE["archive_bytes"] + q.DISK_EXTRA
            for memory, disk in ((required_memory - 1, required_disk),
                                  (required_memory, required_disk - 1)):
                with self.subTest(memory=memory, disk=disk), \
                        patch.object(q, "memory", return_value={
                            "total_memory_bytes": required_memory + 1, "free_memory_bytes": memory}), \
                        patch.object(q, "shutil", SimpleNamespace(
                            disk_usage=lambda path, disk=disk: SimpleNamespace(free=disk))), \
                        self.assertRaises(ValueError):
                    q.capacity(Path(root), model_missing=True, native_expanded_bytes=1)


    def test_template_pin_refuses_changed_bytes_even_with_matching_metadata_fixture(self):
        result = q.inspect_gguf(io.BytesIO(self.fixture))
        self.assertEqual(result["template"]["text"], self.template)
        self.assertIs(result["template"]["protocol_template_admitted"], False)
        self.assertIs(result["full_tensor_payload_verified"], False)
        for text in (self.template + "\n", self.template + "{# changed instruction #}"):
            raw = self.gguf({"tokenizer.chat_template": (8, text)})
            # Even an independently re-admitted metadata fixture cannot change
            # the separately frozen prompt template.
            with self.subTest(text=text[-20:]), \
                    patch.object(q, "METADATA_BYTES", len(raw)), \
                    patch.object(q, "METADATA_SHA256", sha(raw)), \
                    self.assertRaisesRegex(ValueError, "template changed"):
                q.inspect_gguf(io.BytesIO(raw))
        for text in ("", self.template + "\x00", self.template + "x" * q.TEMPLATE_LIMIT):
            with self.subTest(length=len(text)), self.assertRaises(ValueError):
                q.inspect_gguf(io.BytesIO(self.gguf({"tokenizer.chat_template": (8, text)})))

    def test_full_scalar_array_and_output_observation_cannot_silently_omit_extra_metadata(self):
        raw = self.gguf({
            "synthetic.source": (8, "exact extra metadata"),
            "synthetic.flags": (9, (7, [True, False])),
            "synthetic.weight": (6, 0.5)})
        with self.assertRaisesRegex(ValueError, "metadata bytes changed"):
            q.inspect_gguf(io.BytesIO(raw))
        with patch.object(q, "METADATA_BYTES", len(raw)), \
                patch.object(q, "METADATA_SHA256", sha(raw)):
            result = q.inspect_gguf(io.BytesIO(raw))
        self.assertEqual(result["scalar_metadata"]["synthetic.source"], "exact extra metadata")
        self.assertEqual(result["scalar_metadata"]["synthetic.weight"], 0.5)
        self.assertEqual(result["arrays"]["synthetic.flags"],
            {"count": 2, "canonical_sha256": sha(q.encoded([True, False]))})
        self.assertEqual(result["metadata_types"]["synthetic.flags"], 9)
        self.assertEqual(result["metadata_types"]["synthetic.source"], 8)
        with patch.object(q, "SMALL_LIMIT", 1), self.assertRaisesRegex(ValueError, "observation"):
            q.inspect_gguf(io.BytesIO(self.gguf()))

if __name__ == "__main__":
    unittest.main()
