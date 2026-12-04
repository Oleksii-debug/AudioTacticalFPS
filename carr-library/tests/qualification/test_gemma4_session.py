"""Finite real-file contracts for native transcript and Windows ownership evidence.

No model, DLL, process or network is acquired or executed. The full source93
source inventory and real pure protocol are used with explicitly synthetic
native response bodies; this proves evidence binding, never linguistic quality.
"""
from __future__ import annotations

import ast
import copy
import ctypes
from ctypes import wintypes
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import struct
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

APPLICATION = Path(__file__).resolve().parents[2]
ROOT = Path(os.environ.get("GEMMA4_PREPARATION_ROOT",
    str(APPLICATION / "scripts/qualification/gemma4"))).resolve(strict=True)


def load_source(name, path, blob):
    raw = path.read_bytes()
    actual = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    if actual != blob:
        raise AssertionError("The selected real source fixture changed.")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError("The selected source module cannot be loaded.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


session = load_source("_gemma4_session_contracts", ROOT / "gemma4_session_evidence.py",
                      "ff6625c8be5caf7285fcc3d9c0a0eb869c93290b")
core = load_source("_gemma4_session_real_core", ROOT / "gemma4_core.py",
                   "b1bf30323b1df715eda4ca146b810b457fa9a742")
GEOMETRY_PATH = ROOT / "frozen-request-geometry.json"


def special_pieces(text):
    rows, index = [], 0
    ordered = sorted(core.CONTROL_IDS, key=len, reverse=True)
    while index < len(text):
        token = next((item for item in ordered if text.startswith(item, index)), None)
        if token is not None:
            rows.append({"id": core.CONTROL_IDS[token], "piece": token})
            index += len(token)
        else:
            rows.extend({"id": 1024 + byte, "piece": [byte]}
                        for byte in text[index].encode("utf-8"))
            index += 1
    return {"tokens": rows}


FRAME = core.admitted_frame(special_pieces(core.PREFIX), special_pieces(core.SUFFIX))


def source_geometry_modules():
    """Execute only exact original pure source functions; no application startup."""
    prefix = "_gemma4_geometry_contracts"
    package = ModuleType(prefix); package.__path__ = []
    modules = {prefix: package}
    def selected(relative, blob, names, namespace):
        raw = (APPLICATION / relative).read_bytes()
        actual = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
        if actual != blob:
            raise AssertionError("The exact source geometry module changed.")
        nodes, found = [], set()
        for node in ast.parse(raw).body:
            ids = ({node.name} if isinstance(node, ast.FunctionDef) else
                   {item.id for item in node.targets if isinstance(item, ast.Name)}
                   if isinstance(node, ast.Assign) else set())
            if ids & names:
                if not ids <= names or found & ids:
                    raise AssertionError("Ambiguous selected source nodes.")
                nodes.append(node); found.update(ids)
        if found != names:
            raise AssertionError("Missing selected source nodes.")
        exec(compile(ast.Module(body=nodes, type_ignores=[]), relative, "exec"), namespace)
    common = {"re": re}
    selected("src/carr_library/assistant/models.py",
        "a7ca04dd22ed13df3776f7c5283443a36b36285d", {"text"}, common)
    state = ModuleType(prefix + ".translation_state")
    state.__dict__.update(common, __package__=prefix)
    selected("src/carr_library/assistant/translation_state.py",
        "29c1fdbca9fde300d9b2f850a4dc3a4cd0e63cef",
        {"MAX_SOURCE_CHARACTERS", "GEMMA4_TRANSLATION_MODEL", "_GEMMA4_SOURCE_LIMIT",
         "_GEMMA4_GAP", "_GEMMA4_ABBREVIATIONS", "_gemma4_sentence_end",
         "split_text", "split_gemma4_v1_text"}, state.__dict__)
    literal = load_source(prefix + ".translation_literals",
        APPLICATION / "src/carr_library/assistant/translation_literals.py",
        "ae794ffb16428082e23805d9ff4a5fa0a2ebddd3")
    structure = ModuleType(prefix + ".translation_structure")
    structure.__dict__.update(common, __package__=prefix)
    selected("src/carr_library/assistant/translation_structure.py",
        "14180814455addc6e47f9dbb0bf74fa62a291078",
        {"MAX_SECTIONS", "MAX_CHARACTERS", "_blocks", "section_parts"}, structure.__dict__)
    modules.update({state.__name__: state, literal.__name__: literal, structure.__name__: structure})
    return modules, state, structure


def f32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def native_settings():
    values = copy.deepcopy(core.RECIPE)
    for key, value in values.items():
        if type(value) is float:
            values[key] = f32(value)
    values.update(max_tokens=4096, lora=[], generation_prompt="")
    return values


def native_catalogue(path):
    return ({
        "build_info": "b12774-171527522", "chat_template": core.API_CHAT_TEMPLATE,
        "bos_token": "<bos>", "eos_token": "<eos>", "model_alias": core.REVISION,
        "total_slots": 1, "default_generation_settings": {"n_ctx": 8192},
        "model_path": str(path), "modalities": {"vision": False, "video": False, "audio": False},
        "endpoint_props": False, "endpoint_slots": False, "endpoint_metrics": False,
        "ui": False, "cors_proxy_enabled": False, "is_sleeping": False},
        {"object": "list", "data": [{"id": core.REVISION, "object": "model",
            "owned_by": "llamacpp", "architecture": {
                "input_modalities": ["text"], "output_modalities": ["text"]},
            "meta": {"n_ctx": 8192, "n_vocab": 262144, "n_embd": 3840}}]})


def seal_body(record, kind, raw):
    record[kind + "_utf8"] = raw.decode("utf-8", errors="strict")
    record[kind + "_bytes"] = len(raw)
    record[kind + "_sha256"] = session.sha(raw)


class FiniteWindows:
    """Only the observation API is simulated; all module files are real."""
    def __init__(self, executable, system, paths):
        self.executable, self.system, self.paths = executable, system, list(paths)
        self.handle, self.state, self.belongs = 7001, 0x102, True
        self.opened, self.closed, self.close_ok = [], [], True
        self.needed_override = None
        self.query_ok, self.enumerate_ok = True, True

    def OpenProcess(self, access, inherit, pid):
        self.opened.append((access, inherit, pid))
        return self.handle

    def CloseHandle(self, handle):
        self.closed.append(handle)
        return self.close_ok

    def IsProcessInJob(self, handle, job, result):
        result._obj.value = self.belongs
        return True

    def WaitForSingleObject(self, handle, milliseconds):
        if handle != self.handle or milliseconds != 0:
            raise AssertionError("The witness used a different process or blocking wait.")
        return self.state

    def QueryFullProcessImageNameW(self, handle, flags, output, size):
        output.value = str(self.executable)
        size._obj.value = len(output.value)
        return self.query_ok

    def GetSystemDirectoryW(self, output, size):
        output.value = str(self.system)
        return len(output.value)

    def K32EnumProcessModulesEx(self, handle, output, size, needed, flags):
        for index in range(min(len(self.paths), 1024)):
            output[index] = index + 100
        needed._obj.value = (len(self.paths) * ctypes.sizeof(wintypes.HMODULE)
                             if self.needed_override is None else self.needed_override)
        return self.enumerate_ok

    def K32GetModuleFileNameExW(self, process, module, output, size):
        value = module.value if hasattr(module, "value") else module
        output.value = str(self.paths[value - 100])
        return len(output.value)


class Gemma4SessionEvidenceContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="gemma4-session-contract-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve(strict=True)

    def original(self):
        return session.geometry(GEOMETRY_PATH)

    def transcript(self):
        original = self.original()
        model = self.root / "held-public-synthetic.gguf"
        model.write_bytes(b"finite fixture, no real model or inference")
        matrix = self.root / "matrix"
        wire_dir = matrix / "wire"
        wire_dir.mkdir(parents=True)
        info = {"nonce": "a" * 32, "manifest_sha256": "b" * 64,
                "pid": 101, "endpoint": "http://127.0.0.1:18091"}
        records = []

        def record(method, route, request, response):
            row = {"sequence": len(records) + 1, "method": method, "route": route,
                "status": 200, "response_complete": True, "connection_closed": True,
                "response_utf8_complete": True, "error_type": None}
            seal_body(row, "request", b"" if request is None else core.encoded(request))
            seal_body(row, "response", core.encoded(response))
            records.append(row)

        props, models = native_catalogue(model)
        fixed = 'Gemma4 template admission.\n" exact source \\n bytes "'
        startup = [
            ("GET", "/props", None, props),
            ("GET", "/v1/models", None, models),
            ("POST", "/tokenize", {"content": core.CONTROL_TEXT, "add_special": False,
                "parse_special": True, "with_pieces": True}, special_pieces(core.CONTROL_TEXT)),
            ("POST", "/tokenize", {"content": core.PREFIX, "add_special": False,
                "parse_special": True, "with_pieces": True}, special_pieces(core.PREFIX)),
            ("POST", "/tokenize", {"content": core.SUFFIX, "add_special": False,
                "parse_special": True, "with_pieces": True}, special_pieces(core.SUFFIX)),
            ("POST", "/apply-template", {"messages": [{"role": "user", "content": fixed}],
                "chat_template_kwargs": {"enable_thinking": False},
                "add_generation_prompt": True}, {"prompt": "<|turn>user\n" + fixed + core.SUFFIX})]
        def startup_call(method, route, body):
            expected_method, expected_route, expected_body, response = startup.pop(0)
            self.assertEqual((method, route, body), (expected_method, expected_route, expected_body))
            record(method, route, body, response)
            return response
        frame, identity = core.admit(startup_call, model)
        self.assertEqual(startup, [])
        self.assertEqual(frame, FRAME)
        discovery = core.encoded(core.CATALOG)
        (wire_dir / "response-1.json").write_bytes(discovery)
        wire = [{"index": 1, "method": "GET", "route": "/languages",
                 "response_sha256": session.sha(discovery)}]
        for expected in original["all_expected_ordered_requests"]:
            index, text = expected["index"], expected["q"]
            source, target = expected["source"], expected["target"]
            prompt = core.user_prompt(text, source, target)
            # One synthetic ordinary token represents the complete prompt bytes.
            # It is deliberately unrelated to any real model tokenization.
            record("POST", "/tokenize", {"content": prompt, "add_special": False,
                "parse_special": False, "with_pieces": True},
                {"tokens": [{"id": 42, "piece": prompt}]})
            tokens = [*FRAME.prefix, 42, *FRAME.suffix]
            output = "  Unmodified synthetic output " + str(index) + ".\r\nУкраїна\t  "
            completion = {"index": 0, "id_slot": 0, "content": output,
                "tokens": [81, 82, core.EOT], "tokens_predicted": 3, "tokens_evaluated": len(tokens),
                "stop": True, "truncated": False, "stop_type": "eos", "stopping_word": "",
                "model": core.REVISION, "prompt": core.rendered_prompt(text, source, target),
                "generation_settings": native_settings()}
            record("POST", "/completion", core.completion_request(tokens), completion)
            record("POST", "/detokenize", {"tokens": [81, 82]}, {"content": output})
            request = core.encoded({"q": text, "source": source, "target": target, "format": "text"})
            response = core.encoded({"translatedText": output})
            (wire_dir / ("request-" + str(index) + ".json")).write_bytes(request)
            (wire_dir / ("response-" + str(index) + ".json")).write_bytes(response)
            wire.append({"index": index, "method": "POST", "route": "/translate",
                         "request_sha256": session.sha(request), "response_sha256": session.sha(response),
                         "source_sha256": expected["source_sha256"], "source": source, "target": target})
        live = {"schema": "resonance-gemma4-native-diagnostics/1", "protocol": core.PROTOCOL,
            "revision": core.REVISION, "manifest_sha256": info["manifest_sha256"],
            "model": copy.deepcopy(core.MODEL), "native": copy.deepcopy(core.NATIVE),
            "startup_admission": "PASS",
            "frame_token_ids": {name: list(part) for name, part in FRAME._asdict().items()},
            "native_alive": True, "native_cleanup_complete": False, "native_reader_failed": False,
            "native_pid": 202, "native_admission": identity,
            "native_wire": {"records": records, "total_records": 285, "retained_records": 285,
                "dropped_records": 0, "retained_bytes": sum(len(core.encoded(row)) for row in records),
                "readiness_poll_bodies_retained": False}}
        result = {"raw_wire": wire, "directions": [
            {key: row[key] for key in ("direction", "posts", "source_sha256", "source_characters")}
            for row in original["directions"]]}
        return live, info, original, result, matrix, model

    def verify(self, fixture, *, live=None, original=None, result=None):
        old_live, info, old_original, old_result, matrix, model = fixture
        return session.verify_native_matrix(core, old_live if live is None else live, info,
            old_original if original is None else original,
            old_result if result is None else result, matrix, model)

    def process_fixture(self):
        runtime = self.root / "runtime"
        native = runtime / "native"
        system = self.root / "windows/System32"
        native.mkdir(parents=True)
        system.mkdir(parents=True)
        executable, crt, kernel = native / "llama-server.exe", native / "msvcp140.dll", system / "kernel32.dll"
        for index, path in enumerate((executable, crt, kernel)):
            path.write_bytes(("finite nonexecutable module " + str(index)).encode())
        files = {path.relative_to(runtime).as_posix(): {"bytes": path.stat().st_size,
                 "sha256": session.sha(path.read_bytes())} for path in (executable, crt)}
        owner = SimpleNamespace(pid=101, _job=9001, returncode=None,
            _process_ids=lambda: [101, 202], _members={}, _verified_members=set(),
            _carr_family_quiescent=False, _process=SimpleNamespace(hProcess=7010, hThread=None))
        owner.poll = lambda: owner.returncode
        api = FiniteWindows(executable, system, [executable, crt, kernel])
        return runtime, files, owner, api

    def witness(self, fixture):
        runtime, files, owner, api = fixture
        return session.NativeWitness(owner, 202, runtime, files, api=api)

    def test_real_frozen_geometry_and_real_authored_fixture_bytes_are_unchanged(self):
        original = self.original()
        raw = (ROOT / "probe_installed_gemma4.py").read_bytes()
        self.assertEqual(hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest(),
                         "ee10dda8e9309cf3a4bd04126ecd94304fb7f8d3")
        nodes = [node for node in ast.parse(raw).body if isinstance(node, ast.Assign)
                 and any(isinstance(target, ast.Name) and target.id == "FIXTURES" for target in node.targets)]
        self.assertEqual(len(nodes), 1)
        values = {"__builtins__": {}}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "<frozen-fixtures>", "exec"), values)
        quality = load_source("_gemma4_session_frozen_corpus", APPLICATION / "scripts/res09_quality_cases.py",
                              "38e65befbed5872258cb8a0da12fa882f98d9a25")
        probe = SimpleNamespace(FIXTURES=values["FIXTURES"], quality=quality)
        result = session.fixture_identity(probe, original)
        self.assertEqual((result["quality_cases"], result["long_sources"],
                          result["expected_posts"], result["expected_wire_records"]), (64, 2, 93, 94))
        self.assertEqual([row["index"] for row in original["all_expected_ordered_requests"]], list(range(2, 95)))
        modules, state, structure = source_geometry_modules()
        self.assertEqual(state.GEMMA4_TRANSLATION_MODEL, core.REVISION)
        self.assertEqual(state._GEMMA4_SOURCE_LIMIT, 1000)
        parts, requests, index = [], [], 2
        with patch.dict(sys.modules, modules):
            for language in ("en", "uk"):
                target = "uk" if language == "en" else "en"
                texts = (probe.FIXTURES[language][0] + "\n" + quality.render_cases(language),
                         probe.FIXTURES[language][1])
                for document, text in enumerate(texts):
                    if document:
                        parts.append(dict(source=language, target=target, document=document,
                                          section=None, remote=False, q="\n\n"))
                    sections, fence = structure._blocks(text, markdown=True)
                    self.assertIsNone(fence)
                    self.assertEqual("".join(row["text"] for row in sections), text)
                    for section, row in enumerate(sections):
                        chunks = structure.section_parts(row, splitter=state.split_gemma4_v1_text)
                        self.assertEqual("".join(chunks), row["text"])
                        for part, q in enumerate(chunks):
                            remote = row["kind"] != "literal" and bool(q.strip())
                            item = dict(source=language, target=target, document=document,
                                section=section, part=part, kind=row["kind"], remote=remote, q=q,
                                characters=len(q), source_sha256=session.sha(q.encode("utf-8")))
                            parts.append(item)
                            if remote:
                                self.assertLessEqual(len(q), 1000)
                                requests.append(dict(index=index, **{key: value for key, value in item.items()
                                                                    if key != "remote"}))
                                index += 1
        self.assertEqual(parts, original["all_source_parts"])
        self.assertEqual(requests, original["all_expected_ordered_requests"])
        self.assertEqual([sum(row["source"] == language for row in requests) for language in ("en", "uk")],
                         [47, 46])
        bad = copy.deepcopy(values["FIXTURES"])
        bad["en"] = (bad["en"][0], bad["en"][1] + " ")
        with self.assertRaisesRegex(AssertionError, "original corpus"):
            session.fixture_identity(SimpleNamespace(FIXTURES=bad, quality=quality), original)

    def test_geometry_identity_is_not_resealed_from_observed_count_or_whitespace(self):
        raw = GEOMETRY_PATH.read_bytes()
        path = self.root / "geometry.json"
        for changed in (raw + b"\n", raw.replace(b'"required_posts": 93', b'"required_posts": 82', 1)):
            path.write_bytes(changed)
            with self.assertRaisesRegex(AssertionError, "independently source-derived"):
                session.geometry(path)
        path.write_bytes(raw)
        self.assertEqual(session.geometry(path), self.original())
        os.link(path, self.root / "another-geometry-name")
        with self.assertRaisesRegex(AssertionError, "ordinary"):
            session.geometry(path)

    def test_ordinary_evidence_empty_oversize_hardlink_and_json_ambiguity_refuse(self):
        path = self.root / "body.json"
        path.write_bytes(b"abc")
        self.assertEqual(session.ordinary_bytes(path, maximum=3), b"abc")
        with self.assertRaisesRegex(AssertionError, "ordinary"):
            session.ordinary_bytes(path, maximum=2)
        path.write_bytes(b"")
        with self.assertRaisesRegex(AssertionError, "ordinary"):
            session.ordinary_bytes(path)
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}', b"\xff"):
            with self.subTest(raw=raw), self.assertRaises((AssertionError, ValueError, UnicodeError)):
                session.decode(raw)

    def test_private_live_reader_uses_only_fixed_numeric_route_and_closes_on_every_verdict(self):
        calls, closed = [], []
        info = {"nonce": "a" * 32, "endpoint": "http://127.0.0.1:18091"}
        class Connection:
            def __init__(inner, host, port, timeout):
                calls.append(("open", host, port, timeout))
            def request(inner, method, route, headers):
                calls.append((method, route, headers))
            def getresponse(inner):
                return SimpleNamespace(status=200,
                    getheader=lambda name, default=None: "application/json" if name == "Content-Type" else default,
                    read=lambda limit: b'{"retained":"raw"}')
            def close(inner):
                closed.append(True)
        with patch.object(session.http.client, "HTTPConnection", Connection):
            raw, value = session.read_live(info)
            self.assertEqual(raw, b'{"retained":"raw"}')
            self.assertEqual(value, {"retained": "raw"})
            for bad in ({**info, "endpoint": "http://localhost:18091"},
                        {**info, "nonce": "A" * 32}, {**info, "nonce": "../foreign"}):
                with self.assertRaisesRegex(AssertionError, "owned bridge"):
                    session.read_live(bad)
        self.assertEqual(closed, [True])
        self.assertEqual(calls, [
            ("open", "127.0.0.1", 18091, 15),
            ("GET", "/diagnostics/" + "a" * 32, {"Accept": "application/json", "Connection": "close"})])

    def test_live_reader_status_encoding_json_and_bound_failures_always_close(self):
        info = {"nonce": "a" * 32, "endpoint": "http://127.0.0.1:18091"}
        for variant in ("status", "encoding", "type", "empty", "limit", "duplicate", "read-error"):
            closed = []
            def read(limit):
                self.assertEqual(limit, 65)
                if variant == "read-error":
                    raise OSError("finite read failure")
                return {"empty": b"", "limit": b"x" * 65,
                        "duplicate": b'{"x":1,"x":2}'}.get(variant, b'{"x":1}')
            response = SimpleNamespace(status=503 if variant == "status" else 200, read=read,
                getheader=lambda name, default=None: (
                    "gzip" if name == "Content-Encoding" and variant == "encoding" else
                    "text/plain" if name == "Content-Type" and variant == "type" else
                    "application/json" if name == "Content-Type" else default))
            connection = SimpleNamespace(request=lambda *a, **k: None, getresponse=lambda: response,
                                         close=lambda: closed.append(True))
            with self.subTest(variant=variant), patch.object(session, "LIVE_LIMIT", 64):
                with patch.object(session.http.client, "HTTPConnection", return_value=connection):
                    with self.assertRaises((AssertionError, OSError)):
                        session.read_live(info)
            self.assertEqual(closed, [True])

    def test_full285_native_bodies_bind_exact93_frozen_sources_and_verbatim_outputs(self):
        fixture = self.transcript()
        before = {path.name: path.read_bytes() for path in (fixture[4] / "wire").iterdir()}
        with patch.object(session.http.client, "HTTPConnection", side_effect=AssertionError("No network in replay.")):
            proof = self.verify(fixture)
        self.assertEqual((proof["generic_wire_records"], proof["translation_posts"],
                          proof["native_calls"], proof["native_completions"]), (94, 93, 285, 93))
        self.assertEqual(len(proof["all_bindings"]), 93)
        self.assertEqual(proof["all_bindings"][0]["native_sequences"], [7, 8, 9])
        self.assertEqual(proof["all_bindings"][-1]["native_sequences"], [283, 284, 285])
        self.assertFalse(proof["raw_output_rewriting"])
        self.assertFalse(proof["extra_inference_or_retry"])
        self.assertTrue(proof["raw_native_bodies_preserved"])
        self.assertTrue(proof["documented_empty_framing_only"])
        self.assertFalse(proof["translation_wording_rewriting"])
        self.assertEqual(proof["model_suppressed_token_ids"], [258883, 258882])
        self.assertEqual(before, {path.name: path.read_bytes() for path in (fixture[4] / "wire").iterdir()})
        self.assertIn(b"Unmodified synthetic output 2.", before["response-2.json"])
        self.assertIn(b"\\r\\n", before["response-2.json"])

    def test_live_identity_lifecycle_loss_and_body_hash_refusals_are_independent(self):
        fixture = self.transcript()
        valid, info = fixture[:2]
        variants = []
        for key, value in (("protocol", "other"), ("frame_token_ids", {"prefix": [2]}),
                            ("native_pid", info["pid"]), ("native_pid", True), ("native_alive", False),
                            ("native_cleanup_complete", True), ("native_reader_failed", True)):
            bad = copy.deepcopy(valid); bad[key] = value; variants.append(bad)
        for key, value in (("dropped_records", 1), ("total_records", 286), ("retained_bytes", 0),
                            ("readiness_poll_bodies_retained", True)):
            bad = copy.deepcopy(valid); bad["native_wire"][key] = value; variants.append(bad)
        for key, value in (("sequence", 2), ("connection_closed", False), ("response_complete", False),
                            ("response_utf8_complete", False), ("status", 500), ("error_type", "OSError"),
                            ("response_sha256", "0" * 64), ("request_bytes", 1)):
            bad = copy.deepcopy(valid); bad["native_wire"]["records"][0][key] = value; variants.append(bad)
        for index, bad in enumerate(variants):
            with self.subTest(index=index), self.assertRaises(AssertionError):
                session.check_live(bad, info, core, completed=True)
        startup = copy.deepcopy(valid)
        startup["native_wire"]["records"] = startup["native_wire"]["records"][:6]
        startup["native_wire"].update(total_records=6, retained_records=6)
        self.assertEqual(len(session.check_live(startup, info, core, completed=False)), 6)
        with self.assertRaisesRegex(AssertionError, "complete native trace"):
            session.check_live(startup, info, core, completed=True)

    def test_rehashed_generic_request_cannot_change_source_direction_or_format(self):
        fixture = self.transcript()
        result, folder = fixture[3], fixture[4] / "wire"
        path = folder / "request-2.json"
        original = path.read_bytes()
        for key, value in (("q", "changed source"), ("source", "uk"), ("target", "en"),
                            ("format", "html"), ("extra", "unused")):
            body = session.decode(original); body[key] = value
            path.write_bytes(core.encoded(body))
            changed = copy.deepcopy(result)
            changed["raw_wire"][1]["request_sha256"] = session.sha(path.read_bytes())
            with self.subTest(key=key), self.assertRaisesRegex(AssertionError, "complete frozen source"):
                self.verify(fixture, result=changed)
        path.write_bytes(original)
        self.assertEqual(self.verify(fixture)["translation_posts"], 93)

    def test_complete_wire_order_catalogue_and_source_direction_counts_are_not_optional(self):
        fixture = self.transcript()
        result = fixture[3]
        variants = []
        bad = copy.deepcopy(result); bad["raw_wire"].pop(); variants.append(bad)
        bad = copy.deepcopy(result); bad["raw_wire"][2]["index"] = 2; variants.append(bad)
        bad = copy.deepcopy(result); bad["raw_wire"][1]["route"] = "/other"; variants.append(bad)
        for key, value in (("posts", 41), ("source_characters", 1), ("source_sha256", "0" * 64)):
            bad = copy.deepcopy(result); bad["directions"][0][key] = value; variants.append(bad)
        for index, bad in enumerate(variants):
            with self.subTest(index=index), self.assertRaises(AssertionError):
                self.verify(fixture, result=bad)
        path = fixture[4] / "wire/response-1.json"
        path.write_bytes(core.encoded([{"code": "en", "name": "English", "targets": ["en", "uk"]}]))
        bad = copy.deepcopy(result); bad["raw_wire"][0]["response_sha256"] = session.sha(path.read_bytes())
        with self.assertRaisesRegex(AssertionError, "language discovery"):
            self.verify(fixture, result=bad)

    def test_resealed_native_recipe_prompt_eos_and_detokenized_output_still_refuse(self):
        fixture = self.transcript()
        for field, value in (("stop_type", "limit"), ("prompt", "rewritten prompt"),
                             ("tokens", [81, 82]), ("generation_settings", {**native_settings(), "seed": 43})):
            live = copy.deepcopy(fixture[0])
            record = live["native_wire"]["records"][7]
            response = session.decode(record["response_utf8"].encode())
            response[field] = value
            seal_body(record, "response", core.encoded(response))
            with self.subTest(field=field), self.assertRaises(core.ProtocolError):
                self.verify(fixture, live=live)
        live = copy.deepcopy(fixture[0])
        record = live["native_wire"]["records"][8]
        seal_body(record, "response", core.encoded({"content": "different decoded bytes"}))
        with self.assertRaises(core.ProtocolError):
            self.verify(fixture, live=live)
        live = copy.deepcopy(fixture[0])
        record = live["native_wire"]["records"][6]
        request = session.decode(record["request_utf8"].encode()); request["parse_special"] = True
        seal_body(record, "request", core.encoded(request))
        with self.assertRaisesRegex(AssertionError, "exact fixed core request"):
            self.verify(fixture, live=live)

    def test_generic_output_trim_or_rewrite_refuses_even_with_matching_new_file_hash(self):
        fixture = self.transcript()
        path = fixture[4] / "wire/response-2.json"
        raw = path.read_bytes()
        value = session.decode(raw)
        for output in (value["translatedText"].strip(), value["translatedText"] + "explanation"):
            path.write_bytes(core.encoded({"translatedText": output}))
            changed = copy.deepcopy(fixture[3])
            changed["raw_wire"][1]["response_sha256"] = session.sha(path.read_bytes())
            with self.subTest(output=output[:40]), self.assertRaisesRegex(AssertionError, "exact native output"):
                self.verify(fixture, result=changed)
        path.write_bytes(raw)

    def test_named_native_handle_membership_and_real_shipped_modules_then_exact_settlement(self):
        fixture = self.process_fixture()
        runtime, files, owner, api = fixture
        witness = self.witness(fixture)
        self.addCleanup(witness.close)
        self.assertEqual(api.opened, [(0x00100410, False, 202)])
        observed = witness.modules()
        self.assertEqual([row["scope"] for row in observed["modules"]],
                         ["EXACT_SHIPPED_RUNTIME", "EXACT_SHIPPED_RUNTIME", "WINDOWS_SYSTEM32"])
        self.assertFalse(observed["host_visual_studio_dependency"])
        self.assertEqual(observed["module_count"], 3)
        self.assertEqual(observed["modules"][1]["sha256"], files["native/msvcp140.dll"]["sha256"])
        api.state = 0
        owner._carr_family_quiescent, owner._job, owner.returncode = True, None, 1
        owner._process.hProcess = None
        self.assertTrue(witness.settlement()["exact_native_handle_signaled"])
        witness.close(); witness.close()
        self.assertEqual(api.closed, [7001])

    def test_foreign_dead_or_nonmember_pid_refuses_and_closes_only_its_own_opened_handle(self):
        fixture = self.process_fixture()
        runtime, files, owner, api = fixture
        for bad in (0, True, 101, 0x100000000, 999):
            with self.subTest(pid=bad), self.assertRaisesRegex(AssertionError, "exact owned Job"):
                session.NativeWitness(owner, bad, runtime, files, api=api)
        self.assertEqual(api.opened, [])
        api.belongs = False
        with self.assertRaisesRegex(AssertionError, "retained native process"):
            self.witness(fixture)
        self.assertEqual(api.closed, [7001])
        api.belongs, api.state = True, 0
        with self.assertRaisesRegex(AssertionError, "not alive"):
            self.witness(fixture)
        self.assertEqual(api.closed, [7001, 7001])
        api.state, api.query_ok = 0x102, False
        with self.assertRaisesRegex(AssertionError, "identify the native executable"):
            self.witness(fixture)
        self.assertEqual(api.closed, [7001, 7001, 7001])
        self.assertEqual(owner._job, 9001)
        self.assertIsNone(owner.returncode)

    def test_loaded_host_crt_foreign_path_missing_primary_and_duplicate_modules_refuse(self):
        fixture = self.process_fixture()
        runtime, files, owner, api = fixture
        witness = self.witness(fixture); self.addCleanup(witness.close)
        original = list(api.paths)
        host_crt = api.system / "msvcp140.dll"; host_crt.write_bytes(original[1].read_bytes())
        foreign = self.root / "host-visual-studio/other.dll"
        foreign.parent.mkdir(); foreign.write_bytes(b"foreign finite file")
        for paths in ([original[0], host_crt, original[2]],
                      [original[0], original[1], foreign],
                      original[1:], original + [original[0]]):
            api.paths = paths
            with self.subTest(paths=[path.name for path in paths]), self.assertRaises(AssertionError):
                witness.modules()
        api.paths = original
        self.assertEqual(witness.modules()["module_count"], 3)

    def test_real_loaded_module_byte_change_hardlink_and_unlisted_local_file_refuse(self):
        fixture = self.process_fixture()
        runtime, files, owner, api = fixture
        witness = self.witness(fixture); self.addCleanup(witness.close)
        crt = api.paths[1]; raw = crt.read_bytes()
        crt.write_bytes(raw + b"changed")
        with self.assertRaisesRegex(AssertionError, "runtime inventory"):
            witness.modules()
        crt.write_bytes(raw)
        alias = self.root / "hardlink.dll"; os.link(crt, alias)
        with self.assertRaisesRegex(AssertionError, "ordinary"):
            witness.modules()
        alias.unlink()
        extra = runtime / "native/unlisted.dll"; extra.write_bytes(b"new")
        api.paths.append(extra)
        with self.assertRaisesRegex(AssertionError, "unlisted or ambiguous"):
            witness.modules()
        api.paths.pop()
        self.assertEqual(witness.modules()["module_count"], 3)

    def test_module_buffer_bounds_and_every_stock_settlement_requirement_stay_strict(self):
        fixture = self.process_fixture()
        runtime, files, owner, api = fixture
        witness = self.witness(fixture); self.addCleanup(witness.close)
        for needed in (0, 1, 1025 * ctypes.sizeof(wintypes.HMODULE)):
            api.needed_override = needed
            with self.subTest(needed=needed), self.assertRaisesRegex(AssertionError, "module inventory"):
                witness.modules()
        api.needed_override = None
        with self.assertRaisesRegex(AssertionError, "not become signaled"):
            witness.settlement()
        api.state = 0
        owner._carr_family_quiescent, owner._job, owner.returncode = True, None, 0
        owner._process.hProcess, owner._process.hThread = None, None
        mutations = [
            (owner, "_carr_family_quiescent", False), (owner, "_job", 1),
            (owner, "_members", {203: 7012}), (owner, "_verified_members", {203}),
            (owner, "returncode", None), (owner._process, "hProcess", 1),
            (owner._process, "hThread", 1)]
        for obj, name, value in mutations:
            original = getattr(obj, name); setattr(obj, name, value)
            with self.subTest(field=name), self.assertRaisesRegex(AssertionError, "complete Job"):
                witness.settlement()
            setattr(obj, name, original)
        self.assertTrue(witness.settlement()["job_handle_closed"])

    def test_witness_close_failure_retains_handle_for_retry_without_foreign_termination(self):
        fixture = self.process_fixture()
        api = fixture[3]
        witness = self.witness(fixture)
        api.close_ok = False
        with self.assertRaisesRegex(AssertionError, "witness handle"):
            witness.close()
        self.assertEqual(witness.handle, 7001)
        api.close_ok = True
        witness.close()
        self.assertIsNone(witness.handle)
        self.assertEqual(api.closed, [7001, 7001])
        self.assertEqual(fixture[2]._job, 9001)
        self.assertIsNone(fixture[2].returncode)

    def test_real_windows_api_binding_assigns_pointer_safe_signatures_without_loading_a_dll(self):
        class Function:
            pass
        names = ("OpenProcess", "CloseHandle", "IsProcessInJob", "WaitForSingleObject",
                 "QueryFullProcessImageNameW", "K32EnumProcessModulesEx",
                 "K32GetModuleFileNameExW", "GetSystemDirectoryW")
        kernel = SimpleNamespace(**{name: Function() for name in names})
        opened = []
        def loader(name, *, use_last_error):
            opened.append((name, use_last_error))
            return kernel
        with patch.object(session.ctypes, "WinDLL", loader, create=True):
            self.assertIs(session.windows_api(), kernel)
        self.assertEqual(opened, [("kernel32", True)])
        self.assertEqual(kernel.OpenProcess.argtypes, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD])
        self.assertIs(kernel.OpenProcess.restype, wintypes.HANDLE)
        self.assertEqual(kernel.IsProcessInJob.argtypes,
                         [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)])
        self.assertEqual(kernel.K32EnumProcessModulesEx.argtypes,
                         [wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE), wintypes.DWORD,
                          ctypes.POINTER(wintypes.DWORD), wintypes.DWORD])
        self.assertIs(kernel.WaitForSingleObject.restype, wintypes.DWORD)
        self.assertEqual(kernel.CloseHandle.argtypes, [wintypes.HANDLE])
        self.assertIs(kernel.CloseHandle.restype, wintypes.BOOL)


if __name__ == "__main__":
    unittest.main()
