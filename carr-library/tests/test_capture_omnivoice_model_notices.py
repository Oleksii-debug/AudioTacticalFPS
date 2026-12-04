"""Whole inert notice-capture contracts; synthetic metadata, no external requests."""
import base64
from copy import deepcopy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import time
import types
import unittest
from unittest.mock import patch
import urllib.error

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/capture_omnivoice_model_notices.py"
SPEC = importlib.util.spec_from_file_location("fixed_omnivoice_notice_subject", SCRIPT)
subject = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(subject)
README = b"---\nlicense: apache-2.0\n---\n# Synthetic notice\nOriginal text is data only.\n"
NOTICE = b"An ordinary synthetic use notice.\n"


def encoded(value):
    return (json.dumps(value, sort_keys=True) + "\n").encode("utf-8")


def fixture(*, notice=False):
    info = dict(id=subject.MODEL_REPOSITORY, sha=subject.REVISION, private=False, gated=False,
                cardData={"license": "cc-by-nc-4.0", "pipeline_tag": "text-to-speech"}, downloads=3)
    files = {"README.md": README}
    if notice:
        files["NOTICE.txt"] = NOTICE
    tree = [dict(type="file", path=name, size=len(raw), oid=subject.git_blob(raw))
            for name, raw in files.items()]
    tree += [dict(type="file", path="omnivoice-base-Q4_K_M.gguf", size=407000000,
                  oid="a" * 40, lfs=dict(oid="b" * 64, size=407000000)),
             dict(type="file", path=".gitattributes", size=10, oid="c" * 40)]
    return info, tree, files


def fetch_fixture(*, notice=False, mutate_after=None, mutate_notice=None):
    info, tree, files = fixture(notice=notice)
    calls, counts = [], {}
    def fetch(url, maximum):
        calls.append((url, maximum))
        counts[url] = counts.get(url, 0) + 1
        if url == subject.INFO_URL:
            value = deepcopy(info)
            if counts[url] == 2 and mutate_after is not None:
                mutate_after("info", value)
            return encoded(value)
        if url == subject.TREE_URL:
            value = deepcopy(tree)
            if counts[url] == 2 and mutate_after is not None:
                mutate_after("tree", value)
            return encoded(value)
        for name, raw in files.items():
            if url == subject.RAW_URLS[name]:
                return mutate_notice(name, raw) if mutate_notice is not None else raw
        raise AssertionError("An unselected URL was requested: " + url)
    return fetch, calls


class Response(io.BytesIO):
    def __init__(self, raw=b"original", *, url=None, status=200, headers=None, close_error=None):
        super().__init__(raw)
        self.url = subject.INFO_URL if url is None else url
        self.status, self.headers, self.close_error = status, headers or {}, close_error
    def geturl(self):
        return self.url
    def close(self):
        super().close()
        if self.close_error is not None:
            raise self.close_error


class Opener:
    def __init__(self, values):
        self.values, self.calls = list(values), []
    def open(self, request, timeout):
        self.calls.append((request.full_url, dict(request.header_items()), timeout))
        value = self.values.pop(0)
        if isinstance(value, BaseException):
            raise value
        return value


def source():
    return dict(commit="d" * 40, tree="e" * 40, clean=True)


class NoticeContracts(unittest.TestCase):
    def test_exact_public_revision_is_bound_without_inferring_license_clearance(self):
        info, tree, files = fixture()
        value = subject.binding(info, tree)
        self.assertEqual(value["revision"], subject.REVISION)
        self.assertEqual(value["original_api_declared_license"], "cc-by-nc-4.0")
        self.assertEqual(value["legal_clearance"], "NOT_ESTABLISHED")
        for change in (dict(sha="0" * 40), dict(id="other/repository"), dict(private=True),
                       dict(gated=True), dict(gated=0), dict(cardData="bad")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                subject.binding(dict(info, **change), tree)

    def test_only_tree_listed_small_allowlisted_notices_are_selected(self):
        info, tree, files = fixture(notice=True)
        value = subject.binding(info, tree)
        self.assertEqual(set(value["notices"]), {"README.md", "NOTICE.txt"})
        self.assertNotIn("NOTICE.txt", value["optional_notice_files_absent"])
        self.assertIn("LICENSE", value["optional_notice_files_absent"])
        self.assertIn("omnivoice-base-Q4_K_M.gguf", value["original_top_level_paths"])
        self.assertNotIn("omnivoice-base-Q4_K_M.gguf", value["notices"])
        self.assertTrue(all(".gguf" not in url.lower() for url in subject.RAW_URLS.values()))

    def test_missing_readme_and_nonordinary_notice_metadata_are_refused(self):
        info, tree, files = fixture()
        candidates = [tree[1:]]
        for change in (dict(size=0), dict(size=True), dict(size=subject.MAX_SMALL + 1),
                       dict(lfs={"oid": "f" * 64}), dict(type="directory"), dict(oid="f" * 64)):
            value = deepcopy(tree)
            value[0].update(change)
            candidates.append(value)
        for candidate in candidates:
            with self.subTest(first=candidate[0]["path"]), self.assertRaises(ValueError):
                subject.binding(info, candidate)

    def test_tree_duplicates_noncanonical_paths_and_entry_caps_are_refused(self):
        info, tree, files = fixture()
        for name in ("../README.md", "/README.md", "x\\README.md", "x//README.md",
                     "x/./README.md", "bad\0name"):
            changed = deepcopy(tree)
            changed[-1]["path"] = name
            with self.subTest(name=name), self.assertRaises(ValueError):
                subject.binding(info, changed)
        with self.assertRaises(ValueError):
            subject.binding(info, tree + [tree[0]])
        with patch.object(subject, "MAX_TREE", 1), self.assertRaises(ValueError):
            subject.binding(info, tree)

    def test_notice_original_git_blob_length_utf8_and_non_lfs_identity(self):
        info, tree, files = fixture()
        bound = subject.binding(info, tree)
        actual = subject.notice_identity("README.md", README, bound)
        self.assertEqual(actual, dict(bytes=len(README), sha256=hashlib.sha256(README).hexdigest(),
                                      git_blob_sha1=subject.git_blob(README)))
        for value in (README + b" ", README[:-1], b"X" * len(README)):
            with self.subTest(size=len(value)), self.assertRaises(ValueError):
                subject.notice_identity("README.md", value, bound)
        for value in (b"\xff", b"ordinary\0binary", b"version https://git-lfs.github.com/spec/v1\n"):
            altered = deepcopy(bound)
            altered["notices"]["README.md"] = dict(bytes=len(value), git_blob_sha1=subject.git_blob(value))
            with self.subTest(value=value), self.assertRaises((ValueError, UnicodeError)):
                subject.notice_identity("README.md", value, altered)

    def test_complete_capture_preserves_disagreeing_api_and_readme_declarations(self):
        fetch, calls = fetch_fixture(notice=True)
        originals = {}
        result = subject.collect(originals, fetch)
        self.assertEqual(result["original_api_declared_license"], "cc-by-nc-4.0")
        self.assertEqual(result["original_readme_license_lines"], ["license: apache-2.0"])
        self.assertEqual(originals["notices/README.md"], README)
        self.assertEqual(originals["notices/NOTICE.txt"], NOTICE)
        self.assertEqual(result["selected_weights"], [])
        self.assertEqual(result["redistribution_rights"], "NOT_ESTABLISHED")
        self.assertEqual(result["delivery_clearance"], "NOT_ESTABLISHED")
        self.assertEqual(len(calls), 6)
        self.assertEqual(set(originals), {"api/before/info.json", "api/before/tree.json",
            "notices/NOTICE.txt", "notices/README.md", "api/after/info.json", "api/after/tree.json"})
        self.assertTrue(all(url in subject.ALLOWED_URLS for url, maximum in calls))

    def test_changed_after_revision_tree_or_card_is_retained_and_refused(self):
        def revision(kind, value):
            if kind == "info":
                value["sha"] = "0" * 40
        def notice(kind, value):
            if kind == "tree":
                value[0]["oid"] = "0" * 40
        def license_change(kind, value):
            if kind == "info":
                value["cardData"]["license"] = "different"
        for mutate in (revision, notice, license_change):
            fetch, calls = fetch_fixture(mutate_after=mutate)
            originals = {}
            with self.subTest(mutate=mutate.__name__), self.assertRaises(ValueError):
                subject.collect(originals, fetch)
            self.assertIn("api/after/info.json", originals)
            self.assertIn("api/after/tree.json", originals)
            self.assertEqual(originals["notices/README.md"], README)

    def test_irrelevant_api_counter_change_is_original_data_not_a_false_binding_change(self):
        def mutate(kind, value):
            if kind == "info":
                value["downloads"] += 1
        fetch, calls = fetch_fixture(mutate_after=mutate)
        originals = {}
        result = subject.collect(originals, fetch)
        self.assertTrue(result["before_after_bindings_equal"])
        self.assertEqual(result["api_original_bytes_equal"], {"info": False, "tree": True})
        self.assertEqual(json.loads(originals["api/after/info.json"])["downloads"], 4)

    def test_rejected_notice_bytes_are_retained_before_original_identity_refusal(self):
        altered = README + b"wrong trailing bytes"
        fetch, calls = fetch_fixture(mutate_notice=lambda name, raw: altered)
        originals = {}
        with self.assertRaises(ValueError):
            subject.collect(originals, fetch)
        self.assertEqual(originals["notices/README.md"], altered)
        self.assertNotIn("api/after/info.json", originals)
        self.assertEqual(len(calls), 3)

    def test_fixed_transport_never_copies_tokens_or_proxy_settings_to_hf(self):
        response, opener = Response(encoded({})), None
        opener = Opener([response])
        with patch.object(subject.urllib.request, "build_opener", return_value=opener) as build, \
                patch.dict(os.environ, {"GITHUB_TOKEN": "excluded", "GH_READ_TOKEN": "excluded",
                                        "HTTP_PROXY": "http://untrusted.invalid"}):
            self.assertEqual(subject.fetch(subject.INFO_URL, subject.MAX_JSON), encoded({}))
        self.assertTrue(response.closed)
        self.assertEqual(opener.calls[0][2], 25)
        self.assertFalse(any(name.lower() == "authorization" for name in opener.calls[0][1]))
        self.assertEqual(build.call_args.args[0].proxies, {})
        for url in (subject.INFO_URL.replace(subject.REVISION, "main"),
                    "https://huggingface.co/" + subject.MODEL_REPOSITORY + "/resolve/" +
                    subject.REVISION + "/omnivoice-base-Q4_K_M.gguf",
                    "https://example.org/README.md"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                subject.fetch(url, subject.MAX_SMALL)

    def test_exact_raw_notice_redirect_closes_original_and_refuses_second_or_foreign_hop(self):
        url = subject.RAW_URLS["README.md"]
        target = "https://huggingface.co/api/resolve-cache/models/" + subject.MODEL_REPOSITORY + "/" + subject.REVISION + "/README.md"
        body = io.BytesIO()
        redirect = urllib.error.HTTPError(url, 307, "redirect", {"Location": target}, body)
        response = Response(README, url=target)
        opener = Opener([redirect, response])
        with patch.object(subject.urllib.request, "build_opener", return_value=opener):
            self.assertEqual(subject.fetch(url, subject.MAX_SMALL), README)
        self.assertTrue(body.closed and response.closed)
        self.assertEqual(len(opener.calls), 2)
        for location in (target.replace(subject.REVISION, "main"),
                         target.replace("/README.md", "/LICENSE"),
                         target.replace("https://huggingface.co", "https://example.org"),
                         target + "#fragment", "https://user:pass@huggingface.co/x"):
            with self.subTest(location=location), self.assertRaises(ValueError):
                subject.checked_redirect(url, location)
        with self.assertRaises(ValueError):
            subject.checked_redirect(subject.INFO_URL, target)
        second_body = io.BytesIO()
        second = urllib.error.HTTPError(target, 302, "second", {"Location": target}, second_body)
        first_body = io.BytesIO()
        first = urllib.error.HTTPError(url, 302, "first", {"Location": target}, first_body)
        with patch.object(subject.urllib.request, "build_opener", return_value=Opener([first, second])):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                subject.fetch(url, subject.MAX_SMALL)
        self.assertIs(caught.exception, second)
        self.assertTrue(first_body.closed and second_body.closed)

    def test_status_encoding_ranges_pagination_and_oversized_responses_refuse_and_close(self):
        candidates = [
            Response(status=206), Response(headers={"Content-Encoding": "gzip"}),
            Response(headers={"Content-Range": "bytes 0-5/10"}),
            Response(headers={"Link": '<https://huggingface.co/next>; rel="next"'}),
            Response(b"12345"),
        ]
        for response in candidates:
            with self.subTest(headers=response.headers), \
                    patch.object(subject.urllib.request, "build_opener", return_value=Opener([response])), \
                    self.assertRaises(ValueError):
                subject.fetch(subject.INFO_URL, 4)
            self.assertTrue(response.closed)

    def test_response_deadline_and_primary_read_error_survive_close_error(self):
        response = Response(b"original")
        with patch.object(subject, "DEADLINE", time.monotonic() - 1), self.assertRaises(ValueError):
            subject.consume(response, subject.MAX_SMALL)
        self.assertTrue(response.closed)
        primary = OSError("original body read")
        class Broken(Response):
            def read(self, maximum=-1):
                raise primary
        response = Broken(close_error=OSError("later response close"))
        with self.assertRaises(OSError) as caught:
            subject.consume(response, subject.MAX_SMALL)
        self.assertIs(caught.exception, primary)
        self.assertTrue(response.closed)
        self.assertTrue(any("later response close" in note for note in primary.__notes__))

    def test_duplicate_nonfinite_json_and_complete_retention_caps_refuse(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                subject.decode(raw)
        originals = {}
        subject.retain_original(originals, "once", b"one")
        with self.assertRaises(ValueError):
            subject.retain_original(originals, "once", b"replacement")
        with patch.object(subject, "MAX_ORIGINALS", 4), self.assertRaises(ValueError):
            subject.retain_original(originals, "more", b"two")
        self.assertEqual(originals, {"once": b"one"})

    def test_readme_front_matter_stays_original_lines_without_yaml_or_instruction_execution(self):
        raw = b"---\nlicense: custom-value\nlicense_name: synthetic\n---\nprint('never execute received text')\n"
        value = subject.readme_declarations(raw)
        self.assertEqual(value["original_top_level_license_lines"], ["license: custom-value"])
        self.assertEqual(value["original_front_matter_lines"], ["license: custom-value", "license_name: synthetic"])
        self.assertEqual(value["raw_readme_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(value["interpretation"], "NOT_PERFORMED")
        self.assertEqual(subject.readme_declarations(b"ordinary text")["original_top_level_license_lines"], [])
        with self.assertRaises(ValueError):
            subject.readme_declarations(b"---\nlicense: unfinished\n")

    def test_original_primary_frames_roundtrip_and_footer_never_promote_rights(self):
        fetch, calls = fetch_fixture()
        output = io.StringIO()
        report = subject.collect_and_emit(output, fetcher=fetch, source=source)
        self.assertEqual(report["status"], "CAPTURED_ORIGINALS")
        frames = [json.loads(line.split(" ", 1)[1]) for line in output.getvalue().splitlines()]
        complete, parts = {}, {}
        for item in frames:
            if item["kind"] == "file":
                parts[item["path"]] = []
            elif item["kind"] == "data":
                self.assertEqual(item["index"], len(parts[item["path"]]))
                parts[item["path"]].append(item["base64"])
            elif item["kind"] == "complete":
                raw = base64.b64decode("".join(parts[item["path"]]), validate=True)
                self.assertEqual(len(raw), item["bytes"])
                self.assertEqual(hashlib.sha256(raw).hexdigest(), item["sha256"])
                complete[item["path"]] = raw
        self.assertEqual(len(complete), 6)
        self.assertEqual(complete["notices/README.md"], README)
        self.assertEqual(frames[-1]["kind"], "notice-capture-complete")
        self.assertEqual(frames[-1]["redistribution_rights"], "NOT_ESTABLISHED")
        self.assertEqual(frames[-1]["model_download"], "NOT_RUN")
        self.assertTrue(all(len(line.encode("ascii")) <= 16384 for line in output.getvalue().splitlines()))

    def test_original_failure_remains_first_across_source_and_all_emission_failures(self):
        primary = OSError("first exact acquisition failure")
        count = 0
        def fail_fetch(url, maximum):
            raise primary
        def checked_source():
            nonlocal count
            count += 1
            if count == 2:
                raise OSError("later source")
            return source()
        class Broken(io.StringIO):
            def write(self, value):
                raise OSError("later primary output")
        with self.assertRaises(OSError) as caught:
            subject.collect_and_emit(Broken(), fetcher=fail_fetch, source=checked_source)
        self.assertIs(caught.exception, primary)
        self.assertTrue(any("later source" in note for note in primary.__notes__))
        self.assertTrue(any("later primary output" in note for note in primary.__notes__))

    def test_source_identity_enforces_exact_parent_and_sanitized_read_only_git(self):
        expected, calls = "d" * 40, []
        answers = {
            ("rev-parse", "HEAD"): expected, ("rev-parse", "HEAD^1"): subject.PARENT,
            ("rev-parse", "HEAD^1^{tree}"): subject.PARENT_TREE,
            ("rev-parse", "HEAD^:carr-library/src"): subject.PRODUCT_SOURCE,
            ("rev-parse", "HEAD:carr-library/src"): subject.PRODUCT_SOURCE,
            ("rev-parse", "HEAD:carr-library/scripts/res09_quality_cases.py"): subject.CORPUS_BLOB,
            ("status", "--porcelain=v1", "--untracked-files=all", "--ignored=matching"): "",
            ("rev-parse", "HEAD^{tree}"): "e" * 40,
        }
        def run(argv, **kwargs):
            calls.append((argv, kwargs))
            operation = tuple(argv[argv.index("-C") + 2:])
            return types.SimpleNamespace(stdout=answers[operation].encode() + b"\n", stderr=b"")
        with patch.dict(os.environ, {"GITHUB_SHA": expected, "GITHUB_TOKEN": "excluded",
                                     "GH_TOKEN": "excluded", "GIT_CONFIG_COUNT": "2"}), \
                patch.object(subject.shutil, "which", return_value=sys.executable), \
                patch.object(subject.subprocess, "run", side_effect=run):
            self.assertEqual(subject.source_identity(), source())
            answers[("rev-parse", "HEAD^1")] = "0" * 40
            with self.assertRaises(ValueError):
                subject.source_identity()
        self.assertTrue(all(c[1]["timeout"] == 20 for c in calls))
        for argv, options in calls:
            self.assertIn("--no-replace-objects", argv)
            self.assertNotIn("GITHUB_TOKEN", options["env"])
            self.assertNotIn("GH_TOKEN", options["env"])
            self.assertNotIn("GIT_CONFIG_COUNT", options["env"])

    def test_changed_final_source_retains_original_capture_and_marks_failure(self):
        fetch, calls = fetch_fixture()
        observed = [source(), dict(commit="f" * 40, tree="e" * 40, clean=True)]
        output = io.StringIO()
        with self.assertRaises(ValueError):
            subject.collect_and_emit(output, fetcher=fetch, source=lambda: observed.pop(0))
        frames = [json.loads(line.split(" ", 1)[1]) for line in output.getvalue().splitlines()]
        self.assertEqual(frames[-1]["status"], "FAIL")
        self.assertEqual(frames[-1]["files"], 6)
        pieces = [item["base64"] for item in frames if item["kind"] == "data" and item["path"] == "capture.json"]
        report = json.loads(base64.b64decode("".join(pieces)))
        self.assertEqual(report["status"], "FAIL")
        self.assertIsNotNone(report["result"])
        self.assertEqual(report["redistribution_rights"], "NOT_ESTABLISHED")

    def test_complete_collection_performs_no_process_or_received_code_execution(self):
        fetch, calls = fetch_fixture()
        with patch.object(subject.subprocess, "run", side_effect=AssertionError("unexpected process")), \
                patch.object(subject, "fetch", side_effect=AssertionError("unexpected external fetch")):
            result = subject.collect_and_emit(io.StringIO(), fetcher=fetch, source=source)
        self.assertEqual(result["received_code_execution"], "NEVER")
        self.assertEqual(result["model_download"], "NOT_RUN")
        self.assertEqual(result["runtime_download"], "NOT_RUN")
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": "other/repo", "GITHUB_REF": subject.BRANCH}), \
                patch.object(subject, "collect_and_emit", side_effect=AssertionError("unapproved branch")):
            with self.assertRaises(ValueError):
                subject.main()


if __name__ == "__main__":
    unittest.main(verbosity=2)
