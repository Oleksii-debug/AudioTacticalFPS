"""Finite original93 CT2 trace, score replay and normal shutdown controls.

Only pinned pure Python and finite token/native objects execute. Every wire file
is real and the complete frozen93 geometry is retained; no model is acquired or
loaded, and synthetic echo candidates are never linguistic evidence.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

REPOSITORY = Path(os.environ.get("TRANSLATION_DIAGNOSTIC_ROOT",
                               str(Path(__file__).resolve().parents[3])))
APPLICATION = REPOSITORY / "carr-library"
ROOT = APPLICATION / "scripts/qualification/madlad7_v2"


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


session = load_source("_madlad_v2_session_contracts", ROOT / "madlad7_v2_session_evidence.py",
                      "316fc4cb38fb999cacc5f214234cdd6c46436f3b")
core = load_source("_madlad_v2_session_core", ROOT / "madlad7_v2_core.py",
                   "981f25b24890e91667d4529238a0a0dfc14e5276")
worker = load_source("_madlad_v2_session_worker", ROOT / "madlad7_v2_owner_worker.py",
                    "abf35fbdb4343c0d5b7af2c86430a0d2b5c623dc")
observed = load_source("_madlad_v2_session_observers", ROOT / "madlad7_v2_backend.py",
                      "49558d4678f3c14fbea9b944dd8f43453fed1e19")
fixture_module = load_source("_madlad_v2_session_finite_tokens",
    APPLICATION / "tests/qualification/test_madlad7_v2_core.py",
    "b48b4d4734e063e6edcb7be2c0212e438db8e2b2")
GEOMETRY_PATH = ROOT / "frozen-request-geometry.json"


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
        "488c9c23209933b86d266e0548064cbf8171cb5e",
        {"MAX_SOURCE_CHARACTERS", "GEMMA4_TRANSLATION_MODEL", "TRANSLATEGEMMA12_TRANSLATION_MODEL",
         "MADLAD7_TRANSLATION_MODEL",
         "_GEMMA4_SOURCE_LIMIT",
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


def reseal_trace(value):
    rows = value["trace"]["records"]
    value["trace"].update(total_records=len(rows), retained_records=len(rows),
        retained_bytes=sum(len(session.encoded(row)) for row in rows))


class MadladV2SessionEvidenceContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original_value = session.geometry(GEOMETRY_PATH)
        tape, stopping = worker.Tape(), threading.Event()
        tokenizer, translator = fixture_module.Tokenizer(), fixture_module.Native()
        def fatal(reason, **kwargs):
            raise AssertionError("Finite native work must not request fatal exit: " + reason)
        service = worker.BoundedInference(core, observed, tokenizer, translator, tape, stopping, fatal)
        cls.original_bodies = {"response-1.json": session.encoded(core.CATALOG)}
        wire = [{"index": 1, "method": "GET", "route": "/languages",
                 "response_sha256": session.sha(cls.original_bodies["response-1.json"])}]
        for row in cls.original_value["all_expected_ordered_requests"]:
            body = {key: row[key] for key in ("q", "source", "target")}
            body["format"] = "text"
            value = service.infer(body["q"], body["source"], body["target"],
                                  disconnected=lambda: False)
            if value != body["q"]:
                raise AssertionError("The finite echo fixture unexpectedly changed source bytes.")
            request, response = session.encoded(body), session.encoded({"translatedText": value})
            suffix = str(row["index"]) + ".json"
            cls.original_bodies["request-" + suffix] = request
            cls.original_bodies["response-" + suffix] = response
            wire.append({"index": row["index"], "method": "POST", "route": "/translate",
                "request_sha256": session.sha(request), "response_sha256": session.sha(response),
                "source_sha256": row["source_sha256"], "source": row["source"],
                "target": row["target"], "elapsed_seconds": 0.25})
        cls.trace = tape.snapshot()
        cls.native_generation = len(translator.calls)
        cls.native_scoring = len(translator.score_calls)
        cls.generic_result = {"schema": "res09-madlad7-v2-installed-runtime-probe/1",
            "status": "APPLICATION_PATH_PASS", "application_commit": session.APP,
            "protocol": core.PROTOCOL, "model_label": core.MODEL_ALIAS,
            "endpoint": "http://127.0.0.1:18093", "profile_id": core.PROFILE_ID,
            "profile_name": core.PROFILE_NAME, "profile_fingerprint": "d" * 64,
            "raw_wire": wire, "directions": [
                {key: row[key] for key in ("direction", "posts", "source_sha256", "source_characters")}
                for row in cls.original_value["directions"]]}

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="madlad-v2-session-contract-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve(strict=True)

    def original(self):
        return session.geometry(GEOMETRY_PATH)

    def transcript(self):
        matrix = self.root / "matrix"
        folder = matrix / "wire"
        folder.mkdir(parents=True)
        for name, raw in self.original_bodies.items():
            (folder / name).write_bytes(raw)
        payload = self.root / "payload"
        (payload / "model").mkdir(parents=True)
        (payload / "model/config.json").write_bytes(b'{"finite":true}\n')
        manifest = {"schema": "resonance-madlad7-owner-runtime/2", "status": "PREPARED",
                    "files": {"model/config.json": {"bytes": 16,
                        "sha256": session.sha(b'{"finite":true}\n')}}}
        # A real small payload manifest, never represented as real model weights.
        actual = (payload / "model/config.json").read_bytes()
        manifest["files"]["model/config.json"]["bytes"] = len(actual)
        raw = session.encoded(manifest)
        path = payload / "manifest.json"
        path.write_bytes(raw)
        info = {"nonce": "a" * 32, "manifest_sha256": session.sha(raw),
                "pid": os.getpid(), "endpoint": "http://127.0.0.1:18093",
                "model_label": core.MODEL_ALIAS, "engine": core.ENGINE,
                "protocol": core.PROTOCOL, "profile_id": core.PROFILE_ID,
                "profile_name": core.PROFILE_NAME, "core_sha256": session.CORE_SHA256,
                "recipe_sha256": session.RECIPE_SHA256}
        inputs = dict(manifest["files"])
        inputs["manifest.json"] = {"bytes": len(raw), "sha256": session.sha(raw)}
        python = {"version_info": [3, 11, 18], "application_commit": session.APP,
            "application_tree": session.APP_TREE, "application_wheel": {
                "bytes": session.WHEEL_BYTES, "sha256": session.WHEEL_SHA256},
            "base_executable": r"C:\finite-core\runtime\python.exe"}
        admission = {"schema": "resonance-madlad7-owner-admitted-runtime/2",
            "admission": "PASS", "manifest_sha256": info["manifest_sha256"],
            "model": dict(session.MODEL), "runtime": dict(session.RUNTIME),
            "engine": core.ENGINE, "protocol": core.PROTOCOL, "profile_id": core.PROFILE_ID,
            "profile_name": core.PROFILE_NAME, "model_alias": core.MODEL_ALIAS,
            "core_sha256": session.CORE_SHA256, "recipe_sha256": session.RECIPE_SHA256,
            "port": 18093, "input_files": inputs, "python": python,
            "actual_runtime_process": {"mode": "DIRECT_CORE_BASE_ISOLATED_NO_SITE",
                "executable": python["base_executable"], "isolated": True,
                "no_site": True, "dont_write_bytecode": True},
            "fixture_scope": "FINITE_SOURCE_IDENTITY_ONLY"}
        live = {"schema": "resonance-madlad7-native-diagnostics/2",
            "health": session.health_identity(info, core), "model": dict(session.MODEL),
            "runtime": dict(session.RUNTIME), "runtime_admission": admission,
            "startup_admission": "PASS", "normal_runtime_after_audit": False,
            "normal_source_after_audit": False, "terminal_error_type": None,
            "forced_process_exit": False, "native_active_at_forced_exit": None,
            "parent_job_settlement": "CALLER_REQUIRED", "trace": copy.deepcopy(self.trace)}
        return live, info, self.original(), copy.deepcopy(self.generic_result), matrix, path

    def verify(self, fixture, *, live=None, original=None, result=None):
        old_live, info, old_original, old_result, matrix, manifest = fixture
        return session.verify_native_matrix(core, old_live if live is None else live, info,
            old_original if original is None else original,
            old_result if result is None else result, matrix, manifest)

    def original_shutdown(self, fixture):
        live, info = fixture[:2]
        final = copy.deepcopy(live)
        final.update(normal_runtime_after_audit=True, normal_source_after_audit=True)
        raw = session.encoded(final)
        admission = copy.deepcopy(live["runtime_admission"])
        after = {"schema": "resonance-madlad7-owner-runtime-after/2",
            "status": "PASS_INPUTS_AND_NATIVE_IDLE", "session_returned": True,
            "session_error_type": None, "manifest_sha256": info["manifest_sha256"],
            "files": copy.deepcopy(admission["input_files"]), "held_input_after_audit": True,
            "model_unloaded": True, "native_pending_before_unload": {"queued": 0, "active": 0}}
        parsed = {"capacity-before.json": {"fixture": "finite numeric observation"},
                  "runtime-admission.json": admission, "runtime-after.json": after}
        files = {}
        context = self.root / "context"
        context.mkdir()
        for name, value in parsed.items():
            content = session.encoded(value)
            (context / name).write_bytes(content)
            files[name] = {"bytes": len(content), "sha256": session.sha(content),
                           "raw_utf8": content.decode("utf-8")}
        optional = {"schema": "resonance-madlad7-v2-optional-diagnostics/2",
            "status": "COMPLETE_JSON", "complete": True, "raw_utf8": raw.decode("utf-8"),
            "bytes": len(raw), "sha256": session.sha(raw), "report": final,
            "runtime_context": {"status": "RETAINED_ORIGINAL_BYTES", "files": files, "parsed": parsed}}
        shutdown = {"health": live["health"], "stdin_lease_closed": True,
            "idle_wait_limit_seconds": 300, "idle_wait_seconds": 0.1,
            "graceful_child_exit": True, "exit_code_before_family_stop": 0,
            "forced_family_stop_required": False, "owned_family_stopped": True,
            "output_readers_settled": True}
        parent = {"native_pid": info["pid"], "exact_native_handle_signaled": True,
            "stock_family_quiescent": True, "job_handle_closed": True,
            "captured_member_handles_empty": True, "stock_owner_returncode": 0,
            "native_is_owned_worker": True}
        return optional, shutdown, parent

    def test_real_frozen_geometry_and_real_authored_fixture_bytes_are_unchanged(self):
        original = self.original()
        raw = (ROOT / "probe_installed_madlad7_v2.py").read_bytes()
        self.assertEqual(hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest(),
                         "eba144fc9276e135af3e789bb960b0135299d9b9")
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
        self.assertEqual(state.GEMMA4_TRANSLATION_MODEL, original["model"])
        self.assertEqual(state.MADLAD7_TRANSLATION_MODEL, core.MODEL_ALIAS)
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
        info = {"nonce": "a" * 32, "endpoint": "http://127.0.0.1:18093"}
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
            for bad in ({**info, "endpoint": "http://localhost:18093"},
                        {**info, "nonce": "A" * 32}, {**info, "nonce": "../foreign"}):
                with self.assertRaisesRegex(AssertionError, "owned bridge"):
                    session.read_live(bad)
        self.assertEqual(closed, [True])
        self.assertEqual(calls, [
            ("open", "127.0.0.1", 18093, 15),
            ("GET", "/diagnostics/" + "a" * 32, {"Accept": "application/json", "Connection": "close"})])

    def test_live_reader_status_encoding_json_and_bound_failures_always_close(self):
        info = {"nonce": "a" * 32, "endpoint": "http://127.0.0.1:18093"}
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


    def test_full93_original_wires_replay_actual_core_and_every_untouched_candidate_without_native_calls(self):
        fixture = self.transcript()
        before = {path.name: path.read_bytes() for path in (fixture[4] / "wire").iterdir()}
        with patch.object(session.http.client, "HTTPConnection",
                          side_effect=AssertionError("No network during replay.")):
            with patch.object(fixture_module.Native, "translate_batch",
                              side_effect=AssertionError("No native generation during replay.")):
                with patch.object(fixture_module.Native, "score_batch",
                                  side_effect=AssertionError("No native scoring during replay.")):
                    proof = self.verify(fixture)
        self.assertEqual((self.native_generation, self.native_scoring), (328, 2624))
        self.assertEqual((proof["generic_wire_records"], proof["translation_posts"],
                          proof["native_generation_calls"], proof["native_score_calls"]), (94, 93, 328, 2624))
        self.assertEqual(len(proof["all_bindings"]), 93)
        self.assertEqual(proof["largest_request_units"], 18)
        sequences = [value for row in proof["all_bindings"] for value in row["native_sequences"]]
        self.assertEqual(sequences, list(range(1, self.trace["total_records"] + 1)))
        self.assertEqual(sum(len(row["candidate_selections"]) for row in proof["all_bindings"]), 328)
        self.assertTrue(proof["all_candidates_and_per_token_scores_preserved"])
        self.assertFalse(proof["raw_output_rewriting"])
        self.assertFalse(proof["extra_inference_or_retry"])
        self.assertEqual(proof["recipe"], core.RECIPE)
        self.assertEqual((proof["application_request_seconds"], proof["worker_request_seconds"]), (600, 570))
        self.assertEqual(before, {path.name: path.read_bytes() for path in (fixture[4] / "wire").iterdir()})

    def test_exact_live_identity_zero_loss_and_empty_startup_remain_mandatory(self):
        fixture = self.transcript()
        good, info = fixture[:2]
        variants = []
        for key, value in (("startup_admission", "NOT_COMPLETED"),
                ("normal_runtime_after_audit", True), ("normal_source_after_audit", True),
                ("terminal_error_type", "ValueError"), ("forced_process_exit", True),
                ("native_active_at_forced_exit", False), ("parent_job_settlement", "PASS")):
            bad = copy.deepcopy(good); bad[key] = value; variants.append(bad)
        for key, value in (("port", 18091), ("profile_id", "madlad7-local-v1"),
                           ("core_sha256", "0" * 64), ("recipe_sha256", "0" * 64)):
            bad = copy.deepcopy(good); bad["runtime_admission"][key] = value; variants.append(bad)
        for key, value in (("mode", "VENV"), ("no_site", False), ("executable", "other.exe")):
            bad = copy.deepcopy(good); bad["runtime_admission"]["actual_runtime_process"][key] = value
            variants.append(bad)
        for key, value in (("dropped_records", 1), ("total_records", True),
                ("retained_records", 0), ("retained_bytes", 0), ("event_limit", 2 * 1024**2),
                ("record_limit", 8192), ("byte_limit", 64 * 1024**2)):
            bad = copy.deepcopy(good); bad["trace"][key] = value; variants.append(bad)
        for key, value in (("sequence", True), ("sequence", 2), ("extra", "unused")):
            bad = copy.deepcopy(good); bad["trace"]["records"][0][key] = value; variants.append(bad)
        bad = copy.deepcopy(good); bad["health"]["pid"] += 1; variants.append(bad)
        bad = copy.deepcopy(good); bad["runtime_admission"]["python"]["application_wheel"]["sha256"] = "0" * 64
        variants.append(bad)
        for index, bad in enumerate(variants):
            with self.subTest(index=index), self.assertRaises(AssertionError):
                session.check_live(bad, info, core, completed=True)
        startup = copy.deepcopy(good)
        startup["trace"] = worker.Tape().snapshot()
        self.assertEqual(session.check_live(startup, info, core, completed=False), [])
        with self.assertRaisesRegex(AssertionError, "complete bounded"):
            session.check_live(startup, info, core, completed=True)
        with self.assertRaisesRegex(AssertionError, "complete bounded"):
            session.check_live(good, info, core, completed=False)

    def test_rehashed_generic_request_cannot_change_source_direction_or_format(self):
        fixture = self.transcript()
        result, folder = fixture[3], fixture[4] / "wire"
        path = folder / "request-2.json"
        original = path.read_bytes()
        for key, value in (("q", "changed source"), ("source", "uk"), ("target", "en"),
                            ("format", "html"), ("extra", "unused")):
            body = session.decode(original); body[key] = value
            path.write_bytes(session.encoded(body))
            changed = copy.deepcopy(result)
            changed["raw_wire"][1]["request_sha256"] = session.sha(path.read_bytes())
            with self.subTest(key=key), self.assertRaisesRegex(AssertionError, "complete frozen source"):
                self.verify(fixture, result=changed)
        path.write_bytes(original)
        self.assertEqual(self.verify(fixture)["translation_posts"], 93)

    def test_complete_wire_order_catalogue_directions_and_fresh_profile_are_not_optional(self):
        fixture = self.transcript()
        result = fixture[3]
        variants = []
        bad = copy.deepcopy(result); bad["raw_wire"].pop(); variants.append(bad)
        bad = copy.deepcopy(result); bad["raw_wire"][2]["index"] = 2; variants.append(bad)
        bad = copy.deepcopy(result); bad["raw_wire"][1]["route"] = "/other"; variants.append(bad)
        for key, value in (("posts", 41), ("source_characters", 1), ("source_sha256", "0" * 64)):
            bad = copy.deepcopy(result); bad["directions"][0][key] = value; variants.append(bad)
        for key, value in (("profile_id", "madlad7-local-v1"), ("profile_name", "old"),
                           ("profile_fingerprint", ""), ("endpoint", "http://127.0.0.1:18091"),
                           ("model_label", "other"), ("application_commit", "0" * 40)):
            bad = copy.deepcopy(result); bad[key] = value; variants.append(bad)
        for index, bad in enumerate(variants):
            with self.subTest(index=index), self.assertRaises(AssertionError):
                self.verify(fixture, result=bad)
        path = fixture[4] / "wire/response-1.json"
        path.write_bytes(session.encoded([{"code": "en", "name": "English", "targets": ["en", "uk"]}]))
        bad = copy.deepcopy(result); bad["raw_wire"][0]["response_sha256"] = session.sha(path.read_bytes())
        with self.assertRaisesRegex(AssertionError, "language discovery"):
            self.verify(fixture, result=bad)

    def test_resealed_generation_all_four_candidates_scoring_eos_and_ranking_still_refuse(self):
        fixture = self.transcript()
        def native(live, phase):
            return next(row["event"]["backend_event"] for row in live["trace"]["records"]
                        if row["event"].get("backend_event", {}).get("phase") == phase)
        changes = [
            ("translate_batch_begin", lambda e: e["kwargs"].__setitem__("beam_size", 2)),
            ("translate_batch_begin", lambda e: e["kwargs"].__setitem__("num_hypotheses", 3)),
            ("translate_batch_returned", lambda e: e["hypotheses"][0].pop()),
            ("translate_batch_returned", lambda e: e["hypotheses"][0][0].pop()),
            ("translate_batch_returned", lambda e: e["hypotheses"][0][0].append(core.EOS)),
            ("translate_batch_returned", lambda e: e["scores"][0].__setitem__(0, 0.1)),
            ("score_batch_begin", lambda e: e["kwargs"].__setitem__("max_input_length", 1)),
            ("score_batch_begin", lambda e: e["sources"][0].__setitem__(0, "<2wrong>")),
            ("score_batch_returned", lambda e: e["results"][0]["tokens"].pop()),
            ("score_batch_returned", lambda e: e["results"][0]["log_probs"].pop()),
            ("score_batch_returned", lambda e: e["results"][0]["log_probs"].__setitem__(0, 0.25)),
            ("candidate_selection", lambda e: e.__setitem__("selected_index", 0)),
        ]
        runtime_errors = {
            2: "translation did not return all four candidates",
            3: "candidate did not finish at a valid EOS boundary",
            4: "candidate did not finish at a valid EOS boundary",
            5: "native beam log-probabilities differ",
            8: "scorer did not return exact target and one EOS",
            9: "scored target log-probabilities differ",
            10: "scored target log-probabilities differ",
        }
        for index, (phase, change) in enumerate(changes):
            bad = copy.deepcopy(fixture[0])
            change(native(bad, phase))
            reseal_trace(bad)
            rejection = (
                self.assertRaisesRegex(RuntimeError, r"\A" + re.escape(runtime_errors[index]) + r"\Z")
                if index in runtime_errors else self.assertRaises((AssertionError, ValueError)))
            with self.subTest(index=index, phase=phase), rejection:
                self.verify(fixture, live=bad)
        self.assertEqual(native(fixture[0], "candidate_selection")["selected_index"], 1)

    def test_resealed_tokenizer_candidate_decode_and_operation_order_cannot_be_rebound(self):
        fixture = self.transcript()
        variants = []
        bad = copy.deepcopy(fixture[0])
        event = next(row["event"]["backend_event"] for row in bad["trace"]["records"]
                     if row["event"].get("backend_event", {}).get("phase") == "encode_returned")
        event["source"] += " "; event["source_sha256"] = session.sha(event["source"].encode("utf-8"))
        variants.append(bad)
        bad = copy.deepcopy(fixture[0])
        event = next(row["event"]["backend_event"] for row in bad["trace"]["records"]
                     if row["event"].get("backend_event", {}).get("phase") == "decode_returned")
        event["text"] += " altered"; event["text_sha256"] = session.sha(event["text"].encode("utf-8"))
        variants.append(bad)
        bad = copy.deepcopy(fixture[0]); bad["trace"]["records"][1]["event"]["request"] = 2
        variants.append(bad)
        for mode in ("delete", "repeat", "reorder"):
            bad = copy.deepcopy(fixture[0]); rows = bad["trace"]["records"]
            if mode == "delete":
                rows.pop(2)
            elif mode == "repeat":
                rows.insert(2, copy.deepcopy(rows[2]))
            else:
                rows[2], rows[3] = rows[3], rows[2]
            for index, row in enumerate(rows, 1):
                row["sequence"] = index
            variants.append(bad)
        for index, bad in enumerate(variants):
            reseal_trace(bad)
            with self.subTest(index=index), self.assertRaises((AssertionError, ValueError)):
                self.verify(fixture, live=bad)

    def test_generic_output_rewrite_refuses_even_with_matching_new_file_hash(self):
        fixture = self.transcript()
        path = fixture[4] / "wire/response-2.json"
        raw = path.read_bytes()
        value = session.decode(raw)["translatedText"]
        for output in (value + " explanation", " " + value, value[:-1]):
            path.write_bytes(session.encoded({"translatedText": output}))
            changed = copy.deepcopy(fixture[3])
            changed["raw_wire"][1]["response_sha256"] = session.sha(path.read_bytes())
            with self.subTest(output=output[:40]), self.assertRaisesRegex(AssertionError, "untouched native"):
                self.verify(fixture, result=changed)
        path.write_bytes(raw)

    def test_original_payload_manifest_and_whole_admitted_inventory_cannot_be_changed(self):
        fixture = self.transcript()
        manifest = fixture[5]
        raw = manifest.read_bytes()
        manifest.write_bytes(raw + b"\n")
        with self.assertRaisesRegex(AssertionError, "persistent payload manifest"):
            self.verify(fixture)
        manifest.write_bytes(raw)
        bad = copy.deepcopy(fixture[0])
        bad["runtime_admission"]["input_files"].pop("model/config.json")
        with self.assertRaisesRegex(AssertionError, "payload inventory"):
            self.verify(fixture, live=bad)
        bad = copy.deepcopy(fixture[0])
        bad["runtime_admission"]["manifest_sha256"] = "0" * 64
        with self.assertRaisesRegex(AssertionError, "runtime admission"):
            self.verify(fixture, live=bad)

    def test_actual_outer600_and_combined_native570_budgets_are_checked_without_widening(self):
        fixture = self.transcript()
        for elapsed in (600.0, True, -0.1, float("inf")):
            result = copy.deepcopy(fixture[3]); result["raw_wire"][1]["elapsed_seconds"] = elapsed
            with self.subTest(http=elapsed), self.assertRaisesRegex(AssertionError, "application deadline"):
                self.verify(fixture, result=result)
        for elapsed in (570.0, True, -0.1):
            bad = copy.deepcopy(fixture[0])
            event = next(row["event"]["backend_event"] for row in bad["trace"]["records"]
                         if "elapsed_seconds" in row["event"].get("backend_event", {}))
            event["elapsed_seconds"] = elapsed
            reseal_trace(bad)
            with self.subTest(native=elapsed), self.assertRaisesRegex(AssertionError, "native operation"):
                self.verify(fixture, live=bad)
        bad = copy.deepcopy(fixture[0])
        for row in bad["trace"]["records"]:
            if row["event"].get("request") == 1 and "elapsed_seconds" in row["event"].get("backend_event", {}):
                row["event"]["backend_event"]["elapsed_seconds"] = 100.0
        reseal_trace(bad)
        with self.assertRaisesRegex(AssertionError, "native time budget"):
            self.verify(fixture, live=bad)

    def test_original_normal_shutdown_binds_full_trace_idle_unload_and_separate_parent_settlement(self):
        fixture = self.transcript()
        optional, shutdown, parent = self.original_shutdown(fixture)
        proof = session.verify_shutdown(optional, shutdown, fixture[0], fixture[1], parent)
        self.assertEqual(proof["status"], "PASS_NORMAL_UNLOAD_AND_PARENT_SETTLEMENT")
        self.assertTrue(proof["all_native_trace_records_unchanged"])
        self.assertTrue(proof["complete_held_payload_after_audit"])
        self.assertEqual(set(proof["runtime_context_files"]),
                         {"capacity-before.json", "runtime-admission.json", "runtime-after.json"})
        variants = []
        for key, value in (("complete", False), ("status", "PARTIAL"), ("sha256", "0" * 64)):
            bad = copy.deepcopy(optional); bad[key] = value; variants.append(bad)
        for key, value in (("normal_runtime_after_audit", False),
                ("normal_source_after_audit", False), ("forced_process_exit", True),
                ("native_active_at_forced_exit", True), ("terminal_error_type", "TimeoutError")):
            bad = copy.deepcopy(optional); bad["report"][key] = value
            raw = session.encoded(bad["report"])
            bad.update(raw_utf8=raw.decode("utf-8"), bytes=len(raw), sha256=session.sha(raw))
            variants.append(bad)
        for key, value in (("model_unloaded", False), ("held_input_after_audit", False),
                ("session_returned", False), ("session_error_type", "ValueError"),
                ("native_pending_before_unload", {"queued": 0, "active": 1}), ("files", {})):
            bad = copy.deepcopy(optional)
            after = bad["runtime_context"]["parsed"]["runtime-after.json"]; after[key] = value
            raw = session.encoded(after)
            bad["runtime_context"]["files"]["runtime-after.json"] = {
                "raw_utf8": raw.decode("utf-8"), "bytes": len(raw), "sha256": session.sha(raw)}
            variants.append(bad)
        bad = copy.deepcopy(optional); bad["runtime_context"]["files"].pop("runtime-after.json")
        variants.append(bad)
        bad = copy.deepcopy(optional)
        bad["runtime_context"]["files"]["runtime-after.json"]["raw_utf8"] = '{"partial":'
        variants.append(bad)
        for index, bad in enumerate(variants):
            with self.subTest(optional=index), self.assertRaises((AssertionError, ValueError)):
                session.verify_shutdown(bad, shutdown, fixture[0], fixture[1], parent)
        for key, value in (("stdin_lease_closed", False), ("idle_wait_limit_seconds", 31),
                ("idle_wait_limit_seconds", 30),
                ("graceful_child_exit", False), ("exit_code_before_family_stop", 1),
                ("forced_family_stop_required", True), ("owned_family_stopped", False),
                ("output_readers_settled", False)):
            bad = {**shutdown, key: value}
            with self.subTest(shutdown=key), self.assertRaises(AssertionError):
                session.verify_shutdown(optional, bad, fixture[0], fixture[1], parent)
        for key, value in (("native_pid", parent["native_pid"] + 1), ("exact_native_handle_signaled", False),
                ("stock_family_quiescent", False), ("job_handle_closed", False),
                ("captured_member_handles_empty", False), ("stock_owner_returncode", 1)):
            bad = {**parent, key: value}
            with self.subTest(parent=key), self.assertRaises(AssertionError):
                session.verify_shutdown(optional, shutdown, fixture[0], fixture[1], bad)


if __name__ == "__main__":
    unittest.main(verbosity=2)
