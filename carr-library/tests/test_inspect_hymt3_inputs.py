"""Complete inert input-inspector contracts: real ZIP/bytes, no network or native code."""
import base64
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import time
import types
import unittest
from unittest import mock
import urllib.error
import zipfile

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/inspect_hymt3_inputs.py"
spec = importlib.util.spec_from_file_location("hymt3_inspector_contract", SCRIPT)
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)
OFFICIAL_TEMPLATE = "{% set ns = namespace(has_head=true) %}{% set loop_messages = messages %}{% for message in loop_messages %}{% set content = message['content'] %}{% if loop.index0 == 0 %}{% if content == '' %}{% set ns.has_head = false %}{% elif message['role'] == 'system' %}{% set content = '<|startoftext|>' + content + '<|extra_4|>' %}{% endif %}{% endif %}{% if message['role'] == 'user' %}{% if loop.index0 == 1 and ns.has_head %}{% set content = content + '<|extra_0|>' %}{% else %}{% set content = '<|startoftext|>' + content + '<|extra_0|>' %}{% endif %}{% elif message['role'] == 'assistant' %}{% set content = content + '<|eos|>' %}{% endif %}{{ content }}{% endfor %}"


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")


def zip_bytes(rows=None):
    rows = rows or [("llama-server.exe", b"ordinary inert server fixture"),
                    ("ggml.dll", b"opaque native fixture"),
                    ("LICENSE.txt", b"Original license\nUnicode \xe2\x98\x83\n")]
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, raw in rows:
            archive.writestr(name, raw)
    return output.getvalue()


def inspect_zip(raw):
    return subject.read_archive(raw, expected_bytes=len(raw),
                                expected_sha256=hashlib.sha256(raw).hexdigest())


def fixture():
    # Literal model/token/template data, with inert archive bytes and synthetic Git trees.
    config = dict(architectures=["HunYuanDenseV1ForCausalLM"], model_type="hunyuan_v1_dense",
        hidden_size=4096, intermediate_size=14336, num_hidden_layers=32, num_attention_heads=32,
        num_key_value_heads=8, head_dim=128, vocab_size=128167,
        bos_token_id=127958, eos_token_id=127960, use_qk_norm=True,
        use_cla=False, tie_word_embeddings=True)
    special = dict(bos_token="<|startoftext|>", eos_token="<|eos|>", pad_token="<|pad|>")
    # The unreferenced 127959 fixture string is inert, not an asserted official role.
    pieces = {127957: "<|endoftext|>", 127958: "<|startoftext|>",
        127959: "inert-special-127959", 127960: "<|eos|>", 127961: "<|pad|>"}
    pieces.update({127962 + index: "<|extra_" + str(index) + "|>" for index in range(204)})
    tokenizer = dict(special, added_tokens_decoder={str(key): dict(content=value,
        special=True, lstrip=False, rstrip=False, single_word=False, normalized=False)
        for key, value in pieces.items()})
    raw = {
        "hf/base/LICENSE.txt": b"Apache License\nVersion 2.0\n",
        "hf/base/README.md": "# Official metadata fixture\nУкраїнська\n".encode("utf-8"),
        "hf/base/config.json": encoded(config),
        "hf/base/generation_config.json": b"{\n  \"do_sample\": true,\n  \"eos_token_id\": [\n    127960,\n    127967\n  ],\n  \"pad_token_id\": 127961,\n  \"repetition_penalty\": 1.05,\n  \"temperature\": 0.7,\n  \"top_k\": 20,\n  \"top_p\": 0.8,\n  \"transformers_version\": \"4.57.1\"\n}\n",
        "hf/base/tokenizer_config.json": encoded(tokenizer),
        "hf/base/special_tokens_map.json": encoded(special),
        "hf/base/chat_template.jinja": OFFICIAL_TEMPLATE.encode("utf-8"),
        "hf/gguf/LICENSE.txt": b"Apache License\nVersion 2.0\n",
        "hf/gguf/README.md": b"GGUF fixture\n",
        "hf/gguf/" + subject.MODEL_NAME:
            ("version https://git-lfs.github.com/spec/v1\noid sha256:" + subject.MODEL_SHA256
             + "\nsize " + str(subject.MODEL_BYTES) + "\n").encode("ascii"),
    }
    asset = dict(id=279867192, name="llama-b6099-bin-win-cpu-x64.zip", state="uploaded",
        size=subject.ARCHIVE_BYTES, digest="sha256:" + subject.ARCHIVE_SHA256,
        browser_download_url=subject.ARCHIVE_URL)
    release = dict(id=237909930, tag_name="b6099",
        target_commitish="25726898e855ec6dffba227f2233a63c57184036",
        draft=False, prerelease=False, assets=[copy.deepcopy(asset)])
    tag = dict(ref="refs/tags/b6099",
               object=dict(type="commit", sha="25726898e855ec6dffba227f2233a63c57184036"))
    data = {subject.GITHUB_INPUTS["release"]: encoded(release),
            subject.GITHUB_INPUTS["tag"]: encoded(tag),
            subject.GITHUB_INPUTS["asset"]: encoded(asset)}
    for role, row in subject.HF.items():
        urls = subject.hf_urls(row)
        info = dict(id=row["repository"], sha=row["revision"], private=False,
                    gated=False, disabled=False, cardData=dict(license="apache-2.0"))
        tree = []
        for name in row["files"]:
            value = raw["hf/" + role + "/" + name]
            item = dict(type="file", path=name, oid=subject.git_blob(value), size=len(value))
            if name == subject.MODEL_NAME:
                item.update(size=8725748608,
                    lfs=dict(size=8725748608, oid=subject.MODEL_SHA256, pointerSize=len(value)))
            tree.append(item)
        data[urls["info"]], data[urls["tree"]] = encoded(info), encoded(tree)
    data.update({url: raw[path] for path, url in subject.SMALL_INPUTS.items()})
    data[subject.ARCHIVE_URL] = zip_bytes()
    return data, raw, (release, tag, asset)


class Response:
    def __init__(self, raw=b"", *, url="", headers=None, read_error=None, close_error=None):
        self.buffer = io.BytesIO(raw)
        self.url, self.headers, self.status = url, headers or {}, 200
        self.read_error, self.close_error, self.closed = read_error, close_error, False

    def geturl(self):
        return self.url

    def read(self, count):
        if self.read_error:
            raise self.read_error
        return self.buffer.read(count)

    def close(self):
        self.closed = True
        self.buffer.close()
        if self.close_error:
            raise self.close_error


class InspectorContracts(unittest.TestCase):
    def setUp(self):
        self.deadline = mock.patch.object(subject, "DEADLINE", time.monotonic() + 300)
        self.deadline.start()
        self.addCleanup(self.deadline.stop)

    def test_duplicate_and_nonfinite_json_are_refused(self):
        self.assertEqual(subject.decode(b"\xef\xbb\xbf{\"uk\":\"ok\"}"), {"uk": "ok"})
        for raw in (b'{"a":1,"a":2}', b'{"x":{"a":1,"a":2}}',
                    b'{"a":NaN}', b'{"a":Infinity}', b'{"a":-Infinity}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                subject.decode(raw)

    def test_exact_release_tag_and_asset_binding(self):
        _, _, values = fixture()
        self.assertEqual(subject.runtime_binding(*values)["commit"], subject.RUNTIME_COMMIT)
        changes = ((0, "id", 1), (0, "draft", True), (0, "target_commitish", "a" * 40),
                   (1, "object", dict(type="tag", sha=subject.RUNTIME_COMMIT)),
                   (2, "size", 1), (2, "digest", "sha256:" + "0" * 64),
                   (2, "browser_download_url", "https://example.invalid/runtime.zip"))
        for index, key, value in changes:
            rows = copy.deepcopy(values)
            rows[index][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                subject.runtime_binding(*rows)
        rows = copy.deepcopy(values)
        rows[0]["assets"].append(copy.deepcopy(rows[2]))
        with self.assertRaisesRegex(ValueError, "exactly one"):
            subject.runtime_binding(*rows)

    def test_hf_revision_tree_and_small_file_allowance(self):
        data, _, _ = fixture()
        for role, row in subject.HF.items():
            urls = subject.hf_urls(row)
            info, tree = (subject.decode(data[urls[key]]) for key in ("info", "tree"))
            admitted = subject.hf_binding(role, info, tree)
            self.assertEqual(set(admitted["files"]), set(row["files"]))
            for key, value in (("sha", "0" * 40), ("private", True), ("gated", True),
                               ("cardData", {"license": "different"})):
                with self.subTest(role=role, key=key), self.assertRaises(ValueError):
                    subject.hf_binding(role, {**info, key: value}, tree)
            for broken in (tree[1:], tree + [copy.deepcopy(tree[0])],
                           [{**tree[0], "size": subject.MAX_SMALL + 1}, *tree[1:]]):
                with self.subTest(role=role), self.assertRaises(ValueError):
                    subject.hf_binding(role, info, broken)
        urls = subject.hf_urls(subject.HF["gguf"])
        info, tree = (subject.decode(data[urls[key]]) for key in ("info", "tree"))
        tree[-1]["lfs"]["oid"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "GGUF"):
            subject.hf_binding("gguf", info, tree)

    def test_git_blob_length_and_literal_pointer_admission(self):
        data, raw, _ = fixture()
        for role, row in subject.HF.items():
            urls = subject.hf_urls(row)
            binding = subject.hf_binding(role, *(subject.decode(data[urls[key]]) for key in ("info", "tree")))
            for name in row["files"]:
                original = raw["hf/" + role + "/" + name]
                result = subject.admit_small(name, original, binding["files"][name])
                self.assertEqual(result["sha256"], hashlib.sha256(original).hexdigest())
                with self.assertRaises(ValueError):
                    subject.admit_small(name, original + b"x", binding["files"][name])
        pointer = raw["hf/gguf/" + subject.MODEL_NAME].replace(b"size ", b"size 0")
        binding = dict(pointer=True, oid=subject.git_blob(pointer), size=subject.MODEL_BYTES)
        with self.assertRaisesRegex(ValueError, "raw LFS pointer"):
            subject.admit_small(subject.MODEL_NAME, pointer, binding)

    def test_actual_model_template_and_tokenizer_contract(self):
        _, raw, _ = fixture()
        observed = subject.metadata_observations(raw)
        self.assertEqual(observed["actual_special_token_ids"]["<|eos|>"], 127960)
        self.assertEqual(observed["template"]["execution"], "NOT_RUN")
        self.assertEqual(observed["weights"], "NOT_DOWNLOADED")
        for key, value in (("model_type", "gemma3"), ("hidden_size", 2048),
                           ("use_qk_norm", False), ("use_cla", True), ("head_dim", True)):
            modified = dict(raw)
            config = subject.decode(modified["hf/base/config.json"])
            config[key] = value
            modified["hf/base/config.json"] = encoded(config)
            with self.subTest(key=key), self.assertRaises(ValueError):
                subject.metadata_observations(modified)
        for path, changed in (
            ("hf/base/chat_template.jinja", b"<start_of_turn>user\n"),
            ("hf/base/tokenizer_config.json", encoded({"bos_token": "wrong"})),
            ("hf/base/generation_config.json", b"[]"),
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                subject.metadata_observations({**raw, path: changed})
        tokenizer = subject.decode(raw["hf/base/tokenizer_config.json"])
        tokenizer["added_tokens_decoder"]["9"] = dict(content="<|extra_0|>")
        with self.assertRaisesRegex(ValueError, "unique"):
            subject.metadata_observations({**raw, "hf/base/tokenizer_config.json": encoded(tokenizer)})

    def test_fixed_fetch_routes_and_credentials_do_not_cross_redirects(self):
        calls = []
        public = "https://release-assets.githubusercontent.com/example/fixed.zip?signature=inert"
        first = Response()
        last = Response(b"zip", url=public)
        def open_request(request, timeout):
            calls.append((request.full_url, dict(request.header_items()), timeout))
            if len(calls) == 1:
                raise urllib.error.HTTPError(request.full_url, 302, "Found", {"Location": public}, first)
            return last
        with mock.patch.object(subject.urllib.request, "build_opener",
                               return_value=types.SimpleNamespace(open=open_request)), \
             mock.patch.dict(os.environ, {"GH_READ_TOKEN": "inert-test-token"}):
            self.assertEqual(subject.fetch(subject.ARCHIVE_URL, 3), b"zip")
        self.assertTrue(first.closed and last.closed)
        self.assertTrue(all("Authorization" not in headers for _, headers, _ in calls))
        for url in (subject.ARCHIVE_URL.replace("b6099", "main"),
                    "https://huggingface.co/tencent/Hy-MT3-7B-GGUF/resolve/main/" + subject.MODEL_NAME):
            with self.assertRaisesRegex(ValueError, "fixed public"):
                subject.fetch(url, 1)
        for target in ("http://release-assets.githubusercontent.com/a", "https://evil.invalid/a",
                       "https://user:secret@release-assets.githubusercontent.com/a",
                       "https://release-assets.githubusercontent.com/a#fragment"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                subject.checked_redirect(subject.ARCHIVE_URL, target)
        hf_url = subject.SMALL_INPUTS["hf/base/config.json"]
        relative = "/api/resolve-cache/models/tencent/Hy-MT3-7B/" + subject.HF["base"]["revision"] + "/config.json"
        self.assertEqual(subject.checked_redirect(hf_url, relative), "https://huggingface.co" + relative)
        with self.assertRaises(ValueError):
            subject.checked_redirect(hf_url, relative.replace(subject.HF["base"]["revision"], "main"))
        url = subject.GITHUB_INPUTS["release"]
        response = Response(b"{}", url=url)
        with mock.patch.object(subject.urllib.request, "build_opener",
                return_value=types.SimpleNamespace(open=lambda request, timeout:
                    (calls.append((request.full_url, dict(request.header_items()), timeout)) or response))), \
             mock.patch.dict(os.environ, {"GH_READ_TOKEN": "inert-test-token"}):
            self.assertEqual(subject.fetch(url, 2), b"{}")
        self.assertEqual(calls[-1][1].get("Authorization"), "Bearer inert-test-token")

    def test_response_deadline_bounds_and_first_error_close(self):
        original = OSError("actual read failed")
        response = Response(read_error=original, close_error=OSError("close failed"))
        with self.assertRaises(OSError) as caught:
            subject.consume(response, 4)
        self.assertIs(caught.exception, original)
        self.assertTrue(response.closed)
        self.assertTrue(any("close failed" in note for note in original.__notes__))
        response = Response(b"12345")
        with self.assertRaisesRegex(ValueError, "byte bound"):
            subject.consume(response, 4)
        self.assertTrue(response.closed)
        with mock.patch.object(subject, "DEADLINE", 0), self.assertRaisesRegex(ValueError, "deadline"):
            subject.consume(Response(b"x"), 1)
        url = subject.GITHUB_INPUTS["asset"]
        response = Response(b"{}", url=url, headers={"Content-Encoding": "gzip"})
        with mock.patch.object(subject.urllib.request, "build_opener",
                return_value=types.SimpleNamespace(open=lambda request, timeout: response)), \
             self.assertRaisesRegex(ValueError, "complete unredirected"):
            subject.fetch(url, 2)
        self.assertTrue(response.closed)

    def test_archive_inventory_reads_all_crc_without_extracting_or_executing(self):
        raw = zip_bytes()
        with mock.patch.object(subject.zipfile.ZipFile, "extractall", side_effect=AssertionError("no extraction")):
            notices, inventory = inspect_zip(raw)
        self.assertEqual(notices, {"LICENSE.txt": b"Original license\nUnicode \xe2\x98\x83\n"})
        self.assertEqual({row["path"] for row in inventory}, {"llama-server.exe", "ggml.dll", "LICENSE.txt"})
        self.assertTrue(all(row["crc_verified"] for row in inventory))
        self.assertEqual(next(row for row in inventory if row["path"] == "ggml.dll")["sha256"],
                         hashlib.sha256(b"opaque native fixture").hexdigest())

    def test_archive_unsafe_names_aliases_types_and_limits(self):
        for extra in (("../foreign", b"x"), ("a//foreign", b"x"), ("a\\foreign", b"x"),
                      ("/absolute", b"x"), ("a:foreign", b"x"), ("LLAMA-SERVER.EXE", b"x"),
                      ("a/\x01foreign", b"x")):
            with self.subTest(name=extra[0]), self.assertRaises(ValueError):
                inspect_zip(zip_bytes([("llama-server.exe", b"fixture"), extra]))
        link = zipfile.ZipInfo("link")
        link.create_system, link.external_attr = 3, (stat.S_IFLNK | 0o777) << 16
        with self.assertRaises(ValueError):
            inspect_zip(zip_bytes([("llama-server.exe", b"fixture"), (link, b"target")]))
        with self.assertRaisesRegex(ValueError, "also a directory"):
            inspect_zip(zip_bytes([("llama-server.exe", b"fixture"), ("part", b"x"), ("part/a", b"y")]))
        with mock.patch.object(subject, "MAX_MEMBERS", 1), self.assertRaises(ValueError):
            inspect_zip(zip_bytes())
        with mock.patch.object(subject, "MAX_EXPANDED", 1), self.assertRaises(ValueError):
            inspect_zip(zip_bytes())
        with mock.patch.object(subject, "MAX_MEMBER", 1), self.assertRaises(ValueError):
            inspect_zip(zip_bytes())

    def test_archive_whole_digest_and_unselected_member_crc(self):
        raw = zip_bytes()
        with self.assertRaisesRegex(ValueError, "authenticated bytes"):
            subject.read_archive(raw, expected_bytes=len(raw), expected_sha256="0" * 64)
        damaged = raw.replace(b"opaque native fixture", b"Opaque native fixture", 1)
        with self.assertRaises(zipfile.BadZipFile):
            inspect_zip(damaged)
        with self.assertRaisesRegex(ValueError, "one original CPU server"):
            inspect_zip(zip_bytes([("readme.txt", b"ordinary fixture")]))

    def test_complete_collection_and_changed_after_metadata_retains_originals(self):
        archive = zip_bytes()
        with mock.patch.object(subject, "ARCHIVE_BYTES", len(archive)), \
             mock.patch.object(subject, "ARCHIVE_SHA256", hashlib.sha256(archive).hexdigest()):
            data, raw, _ = fixture()
            calls, originals = [], {}
            def read(url, limit):
                calls.append(url)
                self.assertLessEqual(len(data[url]), limit)
                return data[url]
            result = subject.inspect_inputs(originals, read)
            self.assertEqual(result["archive"]["sha256"], hashlib.sha256(archive).hexdigest())
            self.assertEqual(result["metadata"]["weights"], "NOT_DOWNLOADED")
            self.assertTrue(all(originals[name] == value for name, value in raw.items()))
            self.assertEqual(set(calls), set(subject.ALLOWED_URLS))
            self.assertFalse(any("/resolve/" in url or "tokenizer.json" in url for url in calls))
            self.assertEqual(subject.decode(originals["runtime-inventory.json"])["full_crc"], "PASS")
            count, partial = {}, {}
            def changed(url, limit):
                count[url] = count.get(url, 0) + 1
                if url == subject.hf_urls(subject.HF["base"])["tree"] and count[url] == 2:
                    rows = subject.decode(data[url])
                    rows[0]["oid"] = "0" * 40
                    return encoded(rows)
                return data[url]
            with self.assertRaisesRegex(ValueError, "metadata changed"):
                subject.inspect_inputs(partial, changed)
            self.assertEqual(partial["hf/base/chat_template.jinja"], raw["hf/base/chat_template.jinja"])
            self.assertIn("api/after/base-tree.json", partial)
        original = OSError("original fixed metadata read failed")
        with self.assertRaises(OSError) as caught:
            subject.inspect_inputs({}, lambda url, limit: (_ for _ in ()).throw(original))
        self.assertIs(caught.exception, original)

    def test_primary_frames_roundtrip_and_write_failures(self):
        raw = ("Українська 😀\r\n" * 1000).encode("utf-8")
        output = io.StringIO()
        subject.emit_original("hf/base/README.md", raw, output)
        frames = [json.loads(line.split(" ", 1)[1]) for line in output.getvalue().splitlines()]
        self.assertEqual(frames[0]["kind"], "file")
        self.assertEqual(frames[-1]["kind"], "complete")
        chunks = [row for row in frames if row["kind"] == "data"]
        self.assertEqual([row["index"] for row in chunks], list(range(len(chunks))))
        self.assertEqual(b"".join(base64.b64decode(row["base64"], validate=True) for row in chunks), raw)
        self.assertEqual(frames[-1]["sha256"], hashlib.sha256(raw).hexdigest())
        class Short(io.StringIO):
            def write(self, value):
                super().write(value)
                return len(value) - 1
        with self.assertRaisesRegex(ValueError, "incomplete"):
            subject.emit_original("empty", b"", Short())
        class Flush(io.StringIO):
            def flush(self):
                raise OSError("flush failed")
        with self.assertRaisesRegex(OSError, "flush failed"):
            subject.emit_original("empty", b"", Flush())

    def test_exact_source_identity_sanitizes_read_only_git(self):
        expected = "e" * 40
        replies = {("rev-parse", "HEAD"): expected,
            ("rev-parse", "HEAD^1"): subject.PARENT,
            ("rev-parse", "HEAD^1^{tree}"): subject.PARENT_TREE,
            ("rev-parse", "HEAD^:carr-library/src"): subject.PRODUCT_SOURCE,
            ("rev-parse", "HEAD:carr-library/src"): subject.PRODUCT_SOURCE,
            ("rev-parse", "HEAD:carr-library/scripts/res09_quality_cases.py"): subject.CORPUS_BLOB,
            ("rev-parse", "HEAD^{tree}"): "f" * 40}
        seen = []
        def run(argv, **kwargs):
            seen.append((argv, kwargs))
            args = tuple(argv[argv.index(str(subject.ROOT)) + 1:])
            return types.SimpleNamespace(stdout=(replies.get(args, "") + "\n").encode("ascii"), stderr=b"")
        with mock.patch.object(subject.shutil, "which", return_value="/ordinary/git"), \
             mock.patch.object(subject.Path, "is_file", return_value=True), \
             mock.patch.object(subject.subprocess, "run", side_effect=run), \
             mock.patch.dict(os.environ, {"GITHUB_SHA": expected, "GH_READ_TOKEN": "inert",
                                          "GIT_CONFIG_COUNT": "7"}):
            result = subject.source_identity()
            self.assertEqual(result["commit"], expected)
            self.assertTrue(result["clean"])
            for argv, kwargs in seen:
                self.assertEqual(argv[0], "/ordinary/git")
                self.assertNotIn("GH_READ_TOKEN", kwargs["env"])
                self.assertNotIn("GIT_CONFIG_COUNT", kwargs["env"])
                self.assertEqual(kwargs["env"]["GIT_OPTIONAL_LOCKS"], "0")
            replies[("rev-parse", "HEAD:carr-library/scripts/res09_quality_cases.py")] = "0" * 40
            with self.assertRaisesRegex(ValueError, "96-pair"):
                subject.source_identity()

    def test_outcome_retains_first_failure_and_never_promotes_partial_inspection(self):
        class Original(Exception):
            def __str__(self):
                raise OSError("format failed")
        original = Original()
        output = types.SimpleNamespace(write=lambda text: (_ for _ in ()).throw(OSError("output failed")),
                                       flush=lambda: None)
        source = mock.Mock(side_effect=[{"commit": "a" * 40}, OSError("source readback failed")])
        with mock.patch.object(subject, "inspect_inputs", side_effect=original), \
             self.assertRaises(Original) as caught:
            subject.inspect_and_emit(output, source=source)
        self.assertIs(caught.exception, original)
        self.assertTrue(any("source readback" in note for note in original.__notes__))
        self.assertTrue(any("output failed" in note for note in original.__notes__))
        archive = zip_bytes()
        with mock.patch.object(subject, "ARCHIVE_BYTES", len(archive)), \
             mock.patch.object(subject, "ARCHIVE_SHA256", hashlib.sha256(archive).hexdigest()):
            data, _, _ = fixture()
            text = io.StringIO()
            report = subject.inspect_and_emit(text, fetcher=lambda url, limit: data[url],
                source=lambda: {"commit": "a" * 40, "tree": "b" * 40, "clean": True})
        self.assertEqual(report["status"], "INSPECTED_NOT_EXECUTED")
        self.assertEqual(report["quality"], "NOT_ACCEPTED")
        self.assertEqual(report["model_download"], "NOT_RUN")
        last = json.loads(text.getvalue().splitlines()[-1].split(" ", 1)[1])
        self.assertEqual(last["kind"], "inspection-complete")
        self.assertFalse(last["runtime_executed"] or last["model_downloaded"])


    def test_complete_special_map_and_original_metadata_hashes(self):
        _, raw, _ = fixture()
        observed = subject.metadata_observations(raw)
        decoder = subject.decode(raw["hf/base/tokenizer_config.json"])["added_tokens_decoder"]
        rows = observed["original_special_tokens"]
        self.assertEqual(len(rows), 209)
        self.assertEqual([row["token_id"] for row in rows], list(range(127957, 128166)))
        self.assertEqual({str(row["token_id"]): row["original"] for row in rows}, decoder)
        self.assertTrue(all(row["original"]["special"] is True for row in rows))
        self.assertEqual(observed["generation_eos"]["ids"], [127960, 127967])
        self.assertEqual(observed["generation_eos"]["pieces"], ["<|eos|>", "<|extra_5|>"])
        self.assertEqual(observed["generation_eos"]["native_eog_equivalence"], "NOT_OBSERVED")
        for path, identity in observed["original_metadata_files"].items():
            self.assertEqual(identity, {"bytes": len(raw[path]),
                "sha256": hashlib.sha256(raw[path]).hexdigest()})
        self.assertEqual(observed["config"], subject.decode(raw["hf/base/config.json"]))
        self.assertEqual(observed["actual_special_token_ids"]["<|endoftext|>"], 127957)

    def test_missing_extra_noncanonical_and_non_special_controls_are_refused(self):
        _, raw, _ = fixture()
        original = subject.decode(raw["hf/base/tokenizer_config.json"])
        def remove(decoder):
            decoder.pop("128165")
        def extra(decoder):
            decoder["128166"] = dict(content="inert-extra", special=True)
        def alias(decoder):
            decoder["0127957"] = decoder.pop("127957")
        def duplicate(decoder):
            decoder["128165"]["content"] = decoder["127957"]["content"]
        def exchange(decoder):
            decoder["127962"], decoder["127966"] = decoder["127966"], decoder["127962"]
        def nonspecial(decoder):
            decoder["128165"]["special"] = False
        def numeric_special(decoder):
            decoder["128165"]["special"] = 1
        def wrong_string(decoder):
            decoder["128165"]["content"] = 7
        def wrong_row(decoder):
            decoder["128165"] = []
        for mutation in (remove, extra, alias, duplicate, exchange, nonspecial,
                         numeric_special, wrong_string, wrong_row):
            changed = copy.deepcopy(original)
            mutation(changed["added_tokens_decoder"])
            with self.subTest(mutation=mutation.__name__), self.assertRaises(ValueError):
                subject.metadata_observations({**raw,
                    "hf/base/tokenizer_config.json": encoded(changed)})

    def test_exact_generation_termination_and_config_types(self):
        _, raw, _ = fixture()
        original = subject.decode(raw["hf/base/generation_config.json"])
        self.assertEqual(len(raw["hf/base/generation_config.json"]), 217)
        self.assertEqual(hashlib.sha256(raw["hf/base/generation_config.json"]).hexdigest(),
                         "f786ed6734246caf78549360455c8bd56f6a8dae891a8e276235edb4a02bef47")
        self.assertNotIn("bos_token_id", original)
        absent = subject.metadata_observations(raw)
        self.assertEqual(absent["generation_bos"], dict(declaration="ABSENT", value=None,
            model_config_bos=127958, tokenizer_bos=127958, native_role="NOT_OBSERVED"))
        self.assertNotIn("bos_token_id", absent["generation_configuration"])
        declared = subject.metadata_observations({**raw,
            "hf/base/generation_config.json": encoded(dict(original, bos_token_id=127958))})
        self.assertEqual(declared["generation_bos"], dict(declaration="DECLARED", value=127958,
            model_config_bos=127958, tokenizer_bos=127958, native_role="NOT_OBSERVED"))
        self.assertEqual(declared["generation_configuration"]["bos_token_id"], 127958)
        bad = [dict(original, eos_token_id=value) for value in
               (127960, [127960], [127967, 127960], [127960, 127960],
                ["127960", 127967], [True, 127967], [127960, 3])]
        bad.extend(dict(original, bos_token_id=value)
                   for value in (None, True, False, 127957, 127958.0, "127958"))
        bad.append(dict(original, pad_token_id=127960))
        for generation in bad:
            with self.subTest(generation=generation), self.assertRaises(ValueError):
                subject.metadata_observations({**raw,
                    "hf/base/generation_config.json": encoded(generation)})
        config = subject.decode(raw["hf/base/config.json"])
        for key, value in (("eos_token_id", 3), ("intermediate_size", 16384),
                           ("intermediate_size", True), ("vocab_size", 128166)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                subject.metadata_observations({**raw,
                    "hf/base/config.json": encoded(dict(config, **{key: value}))})

    def test_mt2_revisions_pointer_and_weight_routes_do_not_admit(self):
        data, raw, _ = fixture()
        for role, previous in (("base", "125aa8a93ef1467be31637a92d434fe3fb78e15f"),
                               ("gguf", "0924f827befbb4f3db4cea8a07dc74fa94024662")):
            urls = subject.hf_urls(subject.HF[role])
            info, tree = (subject.decode(data[urls[key]]) for key in ("info", "tree"))
            for changed in (dict(info, sha=previous),
                            dict(info, id=info["id"].replace("Hy-MT3", "Hy-MT2"))):
                with self.subTest(role=role), self.assertRaises(ValueError):
                    subject.hf_binding(role, changed, tree)
        pointer = ("version https://git-lfs.github.com/spec/v1\n"
            "oid sha256:58b3ad55dd6f6fa08c695cddc34fb5f8f708a844f78ae10508071914b0ed67c0\n"
            "size 7981928896\n").encode("ascii")
        with self.assertRaisesRegex(ValueError, "raw LFS pointer"):
            subject.admit_small(subject.MODEL_NAME, pointer,
                dict(pointer=True, oid=subject.git_blob(pointer), size=subject.MODEL_BYTES))
        pinned_weight = "https://huggingface.co/tencent/Hy-MT3-7B-GGUF/resolve/" + \
            "4447cb3fa166b0a9b7219fe942a7fa979ac46423/Hy-MT3-7B-Q8_0.gguf"
        with mock.patch.object(subject.urllib.request, "build_opener",
                               side_effect=AssertionError("No model or header acquisition")), \
             self.assertRaisesRegex(ValueError, "fixed public"):
            subject.fetch(pinned_weight, 1024)

    def test_fresh_inspection_records_size_gap_without_native_claim(self):
        archive = zip_bytes()
        with mock.patch.object(subject, "ARCHIVE_BYTES", len(archive)), \
             mock.patch.object(subject, "ARCHIVE_SHA256", hashlib.sha256(archive).hexdigest()), \
             mock.patch.object(subject.subprocess, "run",
                               side_effect=AssertionError("No received input execution")):
            data, raw, _ = fixture()
            output = io.StringIO()
            report = subject.inspect_and_emit(output, fetcher=lambda url, maximum: data[url],
                source=lambda: {"commit": "a" * 40, "tree": "b" * 40, "clean": True})
        observed = report["result"]["metadata"]
        self.assertEqual(observed["model_pointer"]["bytes"], 8725748608)
        self.assertEqual(observed["model_pointer"]["size_difference_bytes"], 743819712)
        self.assertEqual(observed["model_pointer"]["size_difference_reason"], "NOT_OBSERVED")
        self.assertLess(observed["model_pointer"]["bytes"], 10 * 1024**3)
        self.assertEqual(observed["original_special_token_count"], 209)
        for key in ("native_token_roles", "native_eog_set", "gguf_header_and_tensors",
                    "full_vocabulary_and_merges"):
            self.assertEqual(observed[key], "NOT_OBSERVED")
        self.assertEqual(observed["runtime_compatibility"], "NOT_ESTABLISHED")
        self.assertEqual(report["model_download"], "NOT_RUN")
        self.assertEqual(report["model_header_download"], "NOT_RUN")
        self.assertEqual(report["runtime_execution"], "NOT_RUN")
        self.assertEqual(report["quality"], "NOT_ACCEPTED")
        self.assertEqual(set(report["result"]["metadata_files"]), set(raw))

    def test_rejected_control_bytes_survive_original_first_error(self):
        archive = zip_bytes()
        with mock.patch.object(subject, "ARCHIVE_BYTES", len(archive)), \
             mock.patch.object(subject, "ARCHIVE_SHA256", hashlib.sha256(archive).hexdigest()):
            data, raw, _ = fixture()
            tokenizer = subject.decode(raw["hf/base/tokenizer_config.json"])
            tokenizer["added_tokens_decoder"]["128165"]["special"] = False
            changed = encoded(tokenizer)
            data[subject.SMALL_INPUTS["hf/base/tokenizer_config.json"]] = changed
            tree_url = subject.hf_urls(subject.HF["base"])["tree"]
            tree = subject.decode(data[tree_url])
            for row in tree:
                if row["path"] == "tokenizer_config.json":
                    row.update(oid=subject.git_blob(changed), size=len(changed))
            data[tree_url] = encoded(tree)
            output = io.StringIO()
            source = mock.Mock(side_effect=[{"commit": "a" * 40},
                                            OSError("later source readback failure")])
            with self.assertRaisesRegex(ValueError, "special=true") as caught:
                subject.inspect_and_emit(output, fetcher=lambda url, maximum: data[url], source=source)
        self.assertTrue(any("later source readback failure" in note
                            for note in caught.exception.__notes__))
        frames = [json.loads(line.split(" ", 1)[1]) for line in output.getvalue().splitlines()]
        def retained(path):
            parts = [row for row in frames if row.get("kind") == "data" and row.get("path") == path]
            self.assertEqual([row["index"] for row in parts], list(range(len(parts))))
            return b"".join(base64.b64decode(row["base64"], validate=True) for row in parts)
        self.assertEqual(retained("hf/base/tokenizer_config.json"), changed)
        report = subject.decode(retained("inspection.json"))
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["error"]["type"], "ValueError")
        self.assertEqual(report["quality"], "NOT_ACCEPTED")
        self.assertEqual(report["model_header_download"], "NOT_RUN")
        self.assertEqual(frames[-1]["status"], "FAIL")


if __name__ == "__main__":
    unittest.main(verbosity=2)
