"""Actual stdlib data/transport contracts for the metadata-only Marian reader."""
import copy
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from urllib.error import HTTPError, URLError

PATH = Path(os.environ["MARIAN_METADATA_HELPER"]).resolve(strict=True)
spec = importlib.util.spec_from_file_location("_marian_metadata_under_test", PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
FIXED_URL = "https://pypi.org/pypi/sacremoses/0.1.1/json"


class Response:
    status = 200

    def __init__(self, raw=b"{}", headers=None):
        self.raw = raw
        self.headers = {} if headers is None else headers
        self.read_calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def read(self, size):
        self.read_calls.append(size)
        return self.raw[:size]


class Opener:
    def __init__(self, events):
        self.events = list(events)
        self.calls = []

    def open(self, request, *, timeout):
        self.calls.append((request, timeout))
        event = self.events.pop(0)
        if isinstance(event, BaseException):
            raise event
        return event


def package(name="sacremoses", version="0.1.1", tag="py3-none-any"):
    filename = name.replace("-", "_") + "-" + version + "-" + tag + ".whl"
    return {"info": {"name": name, "version": version, "requires_dist": [],
                     "requires_python": ">=3.8", "license": "MIT"},
            "urls": [{"packagetype": "bdist_wheel", "yanked": False, "filename": filename,
                      "url": "https://files.pythonhosted.org/packages/public/" + filename,
                      "size": 1234, "digests": {"sha256": "a" * 64}}]}


def official_fixture(direction="en-uk"):
    fixed = mod.MODELS[direction]
    repository, revision = fixed["repository"], fixed["revision"]
    prefix = "https://huggingface.co/" + repository + "/"
    api = "https://huggingface.co/api/models/" + repository
    source, target = direction.split("-")
    config = {"architectures": ["MarianMTModel"], "model_type": "marian", "d_model": 512,
              "encoder_layers": 6, "decoder_layers": 6, "encoder_attention_heads": 8,
              "decoder_attention_heads": 8, "encoder_ffn_dim": 2048, "decoder_ffn_dim": 2048,
              "max_position_embeddings": 512, "vocab_size": 61587, "eos_token_id": 0,
              "pad_token_id": 61586, "decoder_start_token_id": 61586,
              "share_encoder_decoder_embeddings": True, "static_position_embeddings": True}
    vocab = {"</s>": 0, "<unk>": 1, "<pad>": 61586}
    vocab.update({"v" + str(i): i for i in range(2, 61586)})
    bodies = {
        ".gitattributes": b"ordinary metadata",
        "README.md": ("---\nlicense: apache-2.0\n---\n# opus-mt-" + direction + "\n").encode(),
        "config.json": json.dumps(config).encode(),
        "generation_config.json": json.dumps({"num_beams": fixed["beams"], "max_length": 512,
            "renormalize_logits": True, "eos_token_id": 0, "pad_token_id": 61586}).encode(),
        "source.spm": b"synthetic source tokenizer bytes",
        "target.spm": b"synthetic target tokenizer bytes",
        "tokenizer_config.json": json.dumps({"source_lang": source, "target_lang": target}).encode(),
        "vocab.json": json.dumps(vocab).encode(),
    }
    routes, tree = {}, []
    for name, body in bodies.items():
        routes[prefix + "raw/" + revision + "/" + name] = body
        tree.append({"path": name, "type": "file", "size": len(body), "oid": mod.git_blob(body)})
    for name in sorted(mod.LARGE):
        size = fixed["weight_bytes"] if name == "pytorch_model.bin" else 306000000
        digest = fixed["weight_sha256"] if name == "pytorch_model.bin" else "b" * 64
        pointer = ("version https://git-lfs.github.com/spec/v1\noid sha256:" + digest
                   + "\nsize " + str(size) + "\n").encode()
        routes[prefix + "raw/" + revision + "/" + name] = pointer
        tree.append({"path": name, "type": "file", "size": size, "oid": mod.git_blob(pointer),
                     "lfs": {"oid": digest, "size": size}})
    routes[api + "/revision/" + revision] = json.dumps({
        "sha": revision, "private": False, "gated": False,
        "cardData": {"license": "apache-2.0"}}).encode()
    routes[api + "/tree/" + revision + "?recursive=false"] = json.dumps(tree).encode()

    class Reader:
        def __init__(self):
            self.calls = []

        def read(self, url, maximum):
            self.calls.append((url, maximum))
            raw = routes[url]
            if len(raw) > maximum:
                raise AssertionError("fixture exceeded real reader allowance")
            return raw

    return Reader(), routes


class MetadataContracts(unittest.TestCase):
    def reader(self, *events):
        reader = mod.Reader()
        reader.opener = Opener(events)
        return reader

    def test_fixed_routes_never_admit_full_weights_or_wheel_bodies(self):
        for fixed in mod.MODELS.values():
            prefix = "https://huggingface.co/" + fixed["repository"] + "/resolve/" + fixed["revision"] + "/"
            for name in mod.LARGE:
                self.assertNotIn(prefix + name, mod.METADATA_URLS)
        self.assertFalse(any(".whl" in url for url in mod.METADATA_URLS))
        self.assertIn(FIXED_URL, mod.METADATA_URLS)

    def test_unreviewed_initial_url_is_refused_before_transport(self):
        reader = self.reader()
        with self.assertRaises(mod.MetadataRefusal):
            reader.read("https://huggingface.co/unknown/resolve/main/model.bin", 100)
        self.assertEqual(reader.opener.calls, [])

    def test_authorities_credentials_fragments_and_ports_are_refused(self):
        for url in ["http://huggingface.co/x", "https://unknown.example/x",
                    "https://u:p@huggingface.co/x", "https://huggingface.co:444/x",
                    "https://huggingface.co/x#fragment"]:
            with self.subTest(url=url), self.assertRaises(mod.MetadataRefusal):
                mod.allowed(url)

    def test_signed_redirect_is_followed_without_recording_its_url_or_credentials(self):
        signed = "https://us.aws.cdn.hf.co/public/object?signature=synthetic-secret"
        error = HTTPError(FIXED_URL, 302, "redirect", {"Location": signed}, None)
        reader = self.reader(error, Response(b"{}"))
        self.assertEqual(reader.read(FIXED_URL, 32), b"{}")
        self.assertEqual(reader.requests[0]["url"], FIXED_URL)
        self.assertEqual(reader.requests[0]["final_host"], "us.aws.cdn.hf.co")
        self.assertNotIn("synthetic-secret", json.dumps(reader.requests))
        for request, _ in reader.opener.calls:
            self.assertIsNone(request.get_header("Authorization"))
            self.assertIsNone(request.get_header("Cookie"))

    def test_foreign_redirect_stops_before_followup_request(self):
        error = HTTPError(FIXED_URL, 302, "redirect", {"Location": "https://unknown.example/object"}, None)
        reader = self.reader(error)
        with self.assertRaises(mod.MetadataRefusal):
            reader.read(FIXED_URL, 32)
        self.assertEqual(len(reader.opener.calls), 1)

    def test_signed_transport_exception_body_is_suppressed(self):
        reader = self.reader(URLError("https://us.aws.cdn.hf.co/object?signature=synthetic-secret"))
        with self.assertRaises(mod.MetadataRefusal) as caught:
            reader.read(FIXED_URL, 32)
        self.assertNotIn("synthetic-secret", str(caught.exception))
        self.assertIn("URLError", str(caught.exception))
        self.assertEqual(reader.requests, [])

    def test_large_declared_body_is_refused_before_body_read(self):
        response = Response(b"weight", {"Content-Length": "305081481"})
        reader = self.reader(response)
        with self.assertRaises(mod.MetadataRefusal):
            reader.read(FIXED_URL, 1024)
        self.assertEqual(response.read_calls, [])

    def test_unadvertised_oversized_body_is_bounded_and_refused(self):
        response = Response(b"x" * 40)
        reader = self.reader(response)
        with self.assertRaises(mod.MetadataRefusal):
            reader.read(FIXED_URL, 32)
        self.assertEqual(response.read_calls, [33])

    def test_redirect_loop_is_finite(self):
        events = [HTTPError(FIXED_URL, 302, "redirect", {"Location": FIXED_URL}, None)
                  for _ in range(6)]
        reader = self.reader(*events)
        with self.assertRaises(mod.MetadataRefusal):
            reader.read(FIXED_URL, 32)
        self.assertEqual(len(reader.opener.calls), 6)

    def test_deadline_refuses_before_transport(self):
        reader = self.reader()
        reader.deadline = 0
        with self.assertRaises(mod.MetadataRefusal):
            reader.read(FIXED_URL, 32)
        self.assertEqual(reader.opener.calls, [])

    def test_aggregate_budget_is_enforced(self):
        reader = self.reader(Response(b"123"))
        reader.bytes = 48 * 1024**2 - 2
        with self.assertRaises(mod.MetadataRefusal):
            reader.read(FIXED_URL, 32)

    def test_windows_native_wheel_is_selected_over_pure_alternative(self):
        native = package("charset-normalizer", "3.5.3", "cp311-cp311-win_amd64")
        native["urls"].extend(package("charset-normalizer", "3.5.3")["urls"])
        row = mod.select_wheel(native, "charset-normalizer", "3.5.3", "windows")
        self.assertTrue(row["filename"].endswith("cp311-cp311-win_amd64.whl"))

    def test_compatible_abi3_and_pure_wheels_are_data_only(self):
        for name, version, tag in [("tokenizers", "0.22.2", "cp39-abi3-win_amd64"),
                                   ("sacremoses", "0.1.1", "py3-none-any")]:
            row = mod.select_wheel(package(name, version, tag), name, version, "windows")
            self.assertTrue(row["metadata_only"])
            self.assertEqual(row["sha256"], "a" * 64)

    def test_wrong_platform_or_future_abi_is_refused(self):
        for tag in ["cp312-cp312-win_amd64", "cp312-abi3-win_amd64",
                    "cp311-cp311-manylinux2014_x86_64"]:
            with self.subTest(tag=tag), self.assertRaises(mod.MetadataRefusal):
                mod.select_wheel(package(tag=tag), "sacremoses", "0.1.1", "windows")

    def test_yanked_ambiguous_or_untrusted_wheel_metadata_is_refused(self):
        for change in ("yanked", "duplicate", "host", "digest"):
            value = package()
            if change == "yanked":
                value["urls"][0]["yanked"] = True
            elif change == "duplicate":
                value["urls"].append(copy.deepcopy(value["urls"][0]))
            elif change == "host":
                value["urls"][0]["url"] = "https://unknown.example/metadata.whl"
            else:
                value["urls"][0]["digests"]["sha256"] = "not-a-digest"
            with self.subTest(change=change), self.assertRaises(mod.MetadataRefusal):
                mod.select_wheel(value, "sacremoses", "0.1.1", "windows")

    def test_complete_model_admission_reads_only_weight_pointers(self):
        for direction in ("en-uk", "uk-en"):
            reader, _ = official_fixture(direction)
            model, contract = mod.fixed_model(reader, direction)
            self.assertEqual(len(model["assets"]), 10)
            self.assertEqual(set(contract["files"]), mod.INPUT_FILES)
            self.assertEqual(contract["files"]["pytorch_model.bin"]["digest"],
                             mod.MODELS[direction]["weight_sha256"])
            self.assertTrue(all("/resolve/" not in url for url, _ in reader.calls))
            weight_calls = [(url, size) for url, size in reader.calls if url.endswith(tuple(mod.LARGE))]
            self.assertEqual(len(weight_calls), 2)
            self.assertTrue(all("/raw/" in url and size == 1024 for url, size in weight_calls))

    def test_model_gate_is_refused_before_tree_or_small_data(self):
        reader, routes = official_fixture()
        api = "https://huggingface.co/api/models/" + mod.MODELS["en-uk"]["repository"]
        url = api + "/revision/" + mod.MODELS["en-uk"]["revision"]
        value = json.loads(routes[url])
        value["gated"] = "manual"
        routes[url] = json.dumps(value).encode()
        with self.assertRaises(mod.MetadataRefusal):
            mod.fixed_model(reader, "en-uk")
        self.assertEqual(len(reader.calls), 1)

    def test_wrong_ordinary_member_bytes_are_refused(self):
        reader, routes = official_fixture()
        target = next(url for url in routes if url.endswith("/source.spm"))
        routes[target] += b"tamper"
        with self.assertRaises(mod.MetadataRefusal):
            mod.fixed_model(reader, "en-uk")

    def test_changed_weight_pointer_is_refused_without_weight_resolution(self):
        reader, routes = official_fixture()
        fixed = mod.MODELS["en-uk"]
        pointer_url = next(url for url in routes if url.endswith("/pytorch_model.bin"))
        wrong = routes[pointer_url].replace(fixed["weight_sha256"].encode(), b"c" * 64)
        routes[pointer_url] = wrong
        tree_url = next(url for url in routes if "/tree/" in url)
        tree = json.loads(routes[tree_url])
        row = next(row for row in tree if row["path"] == "pytorch_model.bin")
        row["oid"], row["lfs"]["oid"] = mod.git_blob(wrong), "c" * 64
        routes[tree_url] = json.dumps(tree).encode()
        with self.assertRaises(mod.MetadataRefusal):
            mod.fixed_model(reader, "en-uk")
        self.assertFalse(any("/resolve/" in url for url, _ in reader.calls))

    def test_log_escape_roundtrip_and_duplicate_json_refusal(self):
        value = {"text": "# heading\n::warning::synthetic\n"}
        raw = json.dumps(value)
        escaped = raw.replace("#", "\\u0023").replace("::", "\\u003a\\u003a")
        self.assertEqual(mod.decode(escaped.encode()), value)
        self.assertNotIn("::", escaped)
        with self.assertRaises(mod.MetadataRefusal):
            mod.decode(b'{"same":1,"same":2}')


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(MetadataContracts)
    if suite.countTestCases() != 20:
        raise RuntimeError("Expected exact20 metadata contracts.")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun == 20 and not result.skipped else 1)
