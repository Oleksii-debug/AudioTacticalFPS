"""Pure source contracts for the installed MADLAD7 v2 probe's observation boundary."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "scripts/qualification/madlad7_v2/probe_installed_madlad7_v2.py"
NAMES = {
    "require", "origin", "digest", "CountedTransport", "_observed_json",
    "_wire_json", "_wire_text", "_wire_language", "response_evidence",
    "catalog_digest", "discovery_evidence",
}


def load_observer():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"), filename=str(SOURCE))
    nodes = [node for node in tree.body
             if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in NAMES]
    if {node.name for node in nodes} != NAMES:
        raise AssertionError("The real observation boundary is incomplete.")
    namespace = {"argparse": argparse, "json": json, "re": __import__("re"),
                 "sha256": hashlib.sha256, "monotonic": __import__("time").monotonic,
                 "__name__": "_madlad7_v2_observer_contract"}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"), namespace)
    return namespace["CountedTransport"]


def profile(**changes):
    values = dict(local=True, provider="libretranslate-local",
                  endpoint="http://127.0.0.1:18093", fingerprint="fixed-public-fixture")
    values.update(changes)
    return SimpleNamespace(**values)


class ProbeObservationContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.root = Path(self.temporary.name).resolve(strict=True)
        self.Observer = load_observer()
        self.selected = profile()

    def tearDown(self):
        self.temporary.cleanup()

    def body(self):
        return json.dumps({"q": "Public source: QX-17", "source": "en",
                           "target": "uk", "format": "text"},
                          ensure_ascii=False, separators=(",", ":")).encode()

    def test_post_is_retained_before_exactly_one_unchanged_delegation(self):
        root, body, selected = self.root, self.body(), self.selected
        reply = '{"translatedText":"Публічний текст: QX-17"}'.encode()
        cancelled = lambda: False
        seen = []

        class Transport:
            def post(self, actual, route, payload, headers, **options):
                self_outer.assertIs(actual, selected)
                self_outer.assertEqual(route, "/translate")
                self_outer.assertIs(payload, body)
                self_outer.assertEqual(headers, {})
                self_outer.assertIs(options["cancelled"], cancelled)
                self_outer.assertEqual(options["timeout"], 7)
                self_outer.assertEqual((root / "wire/request-1.json").read_bytes(), body)
                seen.append((route, payload))
                return reply

        self_outer = self
        observer = self.Observer(Transport(), selected, root / "wire")
        with patch.dict(self.Observer.post.__globals__, {"monotonic": iter([10.0, 10.25]).__next__}):
            result = observer.post(selected, "/translate", body, {},
                                   cancelled=cancelled, timeout=7)
        self.assertIs(result, reply)
        self.assertEqual(seen, [("/translate", body)])
        self.assertEqual(observer.calls, ["POST"])
        self.assertEqual((root / "wire/response-1.json").read_bytes(), reply)
        self.assertEqual(observer.wire[0]["request_sha256"], hashlib.sha256(body).hexdigest())
        self.assertEqual(observer.wire[0]["response_sha256"], hashlib.sha256(reply).hexdigest())
        self.assertEqual(observer.wire[0]["elapsed_seconds"], 0.25)
        self.assertEqual(observer.posts, [(hashlib.sha256(b"Public source: QX-17").hexdigest(), "en", "uk")])
        self.assertEqual(observer.translation_responses,
                         [(hashlib.sha256(reply).hexdigest(),
                           hashlib.sha256("Публічний текст: QX-17".encode()).hexdigest())])

    def test_discovery_preserves_bom_bytes_and_does_not_translate(self):
        raw = b"\xef\xbb\xbf" + json.dumps([
            {"code": "en", "name": "English", "targets": ["uk"]},
            {"code": "uk", "name": "Ukrainian", "targets": ["en"]},
        ], separators=(",", ":")).encode()
        seen = []

        class Transport:
            def get(self, selected, route, headers, **options):
                seen.append((selected, route, headers, options))
                return raw

        observer = self.Observer(Transport(), self.selected, self.root / "wire")
        self.assertIs(observer.get(self.selected, "/languages", {}, timeout=2), raw)
        self.assertEqual(len(seen), 1)
        self.assertIs(seen[0][0], self.selected)
        self.assertEqual(seen[0][1:], ("/languages", {}, {"timeout": 2}))
        self.assertEqual(observer.calls, ["GET"])
        self.assertEqual(observer.posts, [])
        self.assertEqual(list((self.root / "wire").iterdir()), [self.root / "wire/response-1.json"])
        self.assertEqual((self.root / "wire/response-1.json").read_bytes(), raw)
        self.assertIsNotNone(observer.discovery_responses[0][1])

    def test_failed_post_keeps_original_request_without_invented_response(self):
        body, seen = self.body(), []

        class Transport:
            def post(self, *args, **options):
                seen.append((args, options))
                raise TimeoutError("synthetic transport timeout")

        observer = self.Observer(Transport(), self.selected, self.root / "wire")
        with self.assertRaisesRegex(TimeoutError, "synthetic transport timeout"):
            observer.post(self.selected, "/translate", body, {})
        self.assertEqual(len(seen), 1)
        self.assertEqual(observer.calls, ["POST"])
        self.assertEqual((self.root / "wire/request-1.json").read_bytes(), body)
        self.assertFalse((self.root / "wire/response-1.json").exists())
        self.assertNotIn("response_sha256", observer.wire[0])
        self.assertEqual(observer.translation_responses, [])

    def test_changed_profile_is_refused_before_transport_or_evidence(self):
        class Transport:
            def get(self, *args, **options):
                raise AssertionError("No request is permitted.")
            post = get

        observer = self.Observer(Transport(), self.selected, self.root / "wire")
        for changes in ({"local": False}, {"provider": "other"},
                        {"endpoint": "http://127.0.0.1:18092"}, {"fingerprint": "changed"}):
            with self.subTest(changes=changes), self.assertRaises(RuntimeError):
                observer.post(profile(**changes), "/translate", self.body(), {})
        self.assertEqual(observer.calls, [])
        self.assertEqual(observer.wire, [])
        self.assertEqual(list((self.root / "wire").iterdir()), [])

    def test_wrong_route_headers_or_body_are_not_delegated(self):
        class Transport:
            def post(self, *args, **options):
                raise AssertionError("No request is permitted.")

        observer = self.Observer(Transport(), self.selected, self.root / "wire")
        for route, body, headers in (
                ("/completion", self.body(), {}),
                ("/translate", self.body(), {"Authorization": "synthetic-only"}),
                ("/translate", b'{"q":"x","source":"en","target":"uk","format":"html"}', {}),
                ("/translate", b'{"q":"x","source":"en","target":"uk","format":"text","extra":1}', {})):
            with self.subTest(route=route, headers=bool(headers)), self.assertRaises(RuntimeError):
                observer.post(self.selected, route, body, headers)
        self.assertEqual(observer.calls, [])
        self.assertEqual(list((self.root / "wire").iterdir()), [])

    def test_existing_evidence_directory_is_not_reused(self):
        folder = self.root / "wire"
        folder.mkdir()
        sentinel = folder / "request-1.json"
        sentinel.write_bytes(b"prior evidence")
        with self.assertRaises(FileExistsError):
            self.Observer(object(), self.selected, folder)
        self.assertEqual(sentinel.read_bytes(), b"prior evidence")

    def test_bad_response_is_preserved_without_successful_text_hash(self):
        raw = b'{"translatedText":"x","unexpected":"not accepted"}'

        class Transport:
            def post(self, *args, **options):
                return raw

        observer = self.Observer(Transport(), self.selected, self.root / "wire")
        self.assertIs(observer.post(self.selected, "/translate", self.body(), {}), raw)
        self.assertEqual((self.root / "wire/response-1.json").read_bytes(), raw)
        self.assertEqual(observer.translation_responses,
                         [(hashlib.sha256(raw).hexdigest(), None)])

    def test_mixed_calls_keep_exact_monotonic_file_and_hash_binding(self):
        catalog = b'[{"code":"en","name":"English","targets":["uk"]},{"code":"uk","name":"Ukrainian","targets":["en"]}]'
        reply = b'{"translatedText":"public derivative"}'

        class Transport:
            def get(self, *args, **options):
                return catalog
            def post(self, *args, **options):
                return reply

        observer = self.Observer(Transport(), self.selected, self.root / "wire")
        observer.get(self.selected, "/languages", {})
        observer.post(self.selected, "/translate", self.body(), {})
        self.assertEqual(observer.calls, ["GET", "POST"])
        self.assertEqual([row["index"] for row in observer.wire], [1, 2])
        self.assertEqual({path.name for path in (self.root / "wire").iterdir()},
                         {"response-1.json", "request-2.json", "response-2.json"})
        self.assertEqual(observer.wire[1]["source_sha256"],
                         hashlib.sha256(b"Public source: QX-17").hexdigest())


if __name__ == "__main__":
    unittest.main()
