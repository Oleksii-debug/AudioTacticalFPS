"""Complete inert four-document notice contracts; no external requests."""
import base64
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import sys
import time
import types
import unittest
from unittest.mock import patch
import urllib.error

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/capture_omnivoice_upstream_notices.py"
SPEC = importlib.util.spec_from_file_location("fixed_omnivoice_upstream_notice_subject", SCRIPT)
subject = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(subject)

# These are explicitly synthetic texts. Real notice originals are acquired only
# by the separate fixed collector after its complete source contracts pass.
SYNTHETIC = (
    b"---\nlicense: apache-2.0\n---\n# Synthetic April card\nOriginal A.\n",
    b"---\nlicense: cc-by-nc\n---\n# Synthetic July card\nOriginal B.\n",
    b"Synthetic nested tokenizer terms; an incorporated reference is only data.\n",
    b"Distinct synthetic tokenizer terms from a separate repository.\n",
)


def encoded(value):
    return (json.dumps(value, sort_keys=True) + "\n").encode("utf-8")


def fixture(document, raw):
    info = dict(id=document["repository"], sha=document["revision"], private=False, gated=False,
                cardData={"license": "synthetic-api-declaration"}, downloads=3)
    parent = PurePosixPath(document["path"]).parent
    prefix = "" if str(parent) == "." else str(parent) + "/"
    tree = [
        dict(type="file", path=document["path"], size=len(raw), oid=subject.git_blob(raw)),
        dict(type="file", path=prefix + "unselected.gguf", size=407000000,
             oid="a" * 40, lfs=dict(oid="b" * 64, size=407000000)),
        dict(type="directory", path=prefix + "other_directory", oid="c" * 40),
    ]
    return info, tree


class Scene:
    def __init__(self, *, mutate=None, fail_at=None, failure=None):
        self.documents = deepcopy(subject.DOCUMENTS)
        for document, raw in zip(self.documents, SYNTHETIC):
            document["git_blob_sha1"] = subject.git_blob(raw)
        self.calls = []
        self.mutate, self.fail_at = mutate, fail_at
        self.failure = OSError("fixed synthetic acquisition failed") if failure is None else failure

    def fetch(self, url, maximum):
        ordinal = len(self.calls)
        index, phase_index = divmod(ordinal, 5)
        if index >= len(self.documents):
            raise AssertionError("More than the fixed twenty requests were attempted.")
        document = self.documents[index]
        phases = ("before-info", "before-tree", "raw", "after-info", "after-tree")
        phase = phases[phase_index]
        key = "raw" if phase == "raw" else phase.split("-")[1]
        expected = (subject.URLS[document["id"]][key],
                    subject.MAX_SMALL if phase == "raw" else subject.MAX_JSON)
        if (url, maximum) != expected:
            raise AssertionError("A different URL, order or byte cap was requested.")
        self.calls.append((url, maximum))
        if ordinal == self.fail_at:
            raise self.failure
        raw = SYNTHETIC[index]
        info, tree = fixture(document, raw)
        value = raw if phase == "raw" else deepcopy(info if key == "info" else tree)
        if self.mutate is not None:
            value = self.mutate(index, phase, value)
        return value if phase == "raw" else encoded(value)


@contextmanager
def scene(**kwargs):
    value = Scene(**kwargs)
    # Production URL/repository/revision/path constants are never replaced;
    # only expected OIDs are adapted to explicitly synthetic inert fixtures.
    with patch.object(subject, "DOCUMENTS", value.documents):
        yield value


class Response(io.BytesIO):
    def __init__(self, raw=b"original", *, url=None, status=200, headers=None, close_error=None):
        super().__init__(raw)
        self.url = subject.URLS[subject.DOCUMENTS[0]["id"]]["info"] if url is None else url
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


def unpack(output):
    frames, active, originals = [], {}, {}
    for line in output.getvalue().splitlines():
        prefix, body = line.split(" ", 1)
        if prefix != "RES14_OMNIVOICE_UPSTREAM_NOTICES":
            raise AssertionError("Foreign original frame.")
        if len((line + "\n").encode("ascii")) > 16384:
            raise AssertionError("Original frame cap exceeded.")
        item = json.loads(body)
        frames.append(item)
        if item["kind"] == "file":
            if item["path"] in active or item["path"] in originals:
                raise AssertionError("Duplicate original header.")
            active[item["path"]] = (item, [])
        elif item["kind"] == "data":
            header, chunks = active[item["path"]]
            if item["index"] != len(chunks):
                raise AssertionError("Missing, duplicate or reordered original chunk.")
            chunks.append(base64.b64decode(item["base64"], validate=True))
        elif item["kind"] == "complete":
            header, chunks = active.pop(item["path"])
            if {k: v for k, v in item.items() if k != "kind"} != {
                    k: v for k, v in header.items() if k != "kind"}:
                raise AssertionError("Original footer identity differs.")
            raw = b"".join(chunks)
            if (len(chunks) != item["chunks"] or len(raw) != item["bytes"]
                    or hashlib.sha256(raw).hexdigest() != item["sha256"]):
                raise AssertionError("Original byte identity differs.")
            originals[item["path"]] = raw
    if active:
        raise AssertionError("An original was not completed.")
    return frames, originals


class UpstreamNoticeContracts(unittest.TestCase):
    def test_exact_parent_and_historical_gguf_notice_remain_separate_authorities(self):
        self.assertEqual(subject.PARENT, "f32ee54cd4dca226b263b72a34f52de7d62ce4f8")
        self.assertEqual(subject.PARENT_TREE, "965f21180c198109945e77160cc6068318637318")
        self.assertEqual(subject.PRODUCT_SOURCE, "1464dcdd4e47c9a48332ddd58ce7ce174c28fe7c")
        self.assertEqual(subject.PRIOR_GGUF_NOTICE, dict(
            proof_commit=subject.PARENT, repository="Serveurperso/OmniVoice-GGUF",
            revision="361609388ae572a820d085185bbbe2a2aac4b30e",
            readme_git_blob_sha1="722917ad4cfa15681e6dbf6bdeaef14deb88b5be",
            readme_bytes=3031,
            readme_sha256="f48c3918f37603cc2821433d0a5c454d097e3dfd4a89fe463056719bab6ae00b",
            interpretation="PRESERVE_SEPARATE_HISTORICAL_ORIGINAL"))

    def test_exact_four_document_oids_paths_revisions_and_urls_are_closed(self):
        self.assertEqual([(d["id"], d["repository"], d["revision"], d["path"],
                           d["git_blob_sha1"]) for d in subject.DOCUMENTS], [
            ("omnivoice-april-readme", "k2-fsa/OmniVoice",
             "1d8c8a8fd2510535edab4f55aeae328b3e8a456e", "README.md",
             "35baac15316d81cd8bb69420ce5befee40f9351b"),
            ("omnivoice-july-readme", "k2-fsa/OmniVoice",
             "c5fdb5ccb189668d56333f77ba2629f4cd7535f4", "README.md",
             "d34ff79ef4f3c48658aa47044df30a88607ee304"),
            ("omnivoice-tokenizer-license", "k2-fsa/OmniVoice",
             "c5fdb5ccb189668d56333f77ba2629f4cd7535f4", "audio_tokenizer/LICENSE",
             "000139f87ffdc03106fc422a3bd3cebebb9808b3"),
            ("higgs-tokenizer-license", "bosonai/higgs-audio-v2-tokenizer",
             "8e4ffa88afb96da78dd04984dca0415a289f872b", "LICENSE",
             "3275de3797b6932a91d4a7b3db41494f933305e6"),
        ])
        self.assertEqual(len(subject.RAW_URLS), 4)
        self.assertEqual(len(subject.ALLOWED_URLS), 11)  # July info URL is shared.
        for document in subject.DOCUMENTS:
            urls = subject.URLS[document["id"]]
            self.assertEqual(set(urls), {"info", "tree", "raw"})
            self.assertEqual(urls["raw"], "https://huggingface.co/" +
                document["repository"] + "/raw/" + document["revision"] + "/" + document["path"])
            self.assertNotIn("/resolve/", urls["raw"])
            self.assertNotIn(".gguf", urls["raw"].lower())
            self.assertIn("?recursive=false&expand=false", urls["tree"])
        self.assertEqual(subject.URLS["omnivoice-tokenizer-license"]["tree"],
            "https://huggingface.co/api/models/k2-fsa/OmniVoice/tree/"
            "c5fdb5ccb189668d56333f77ba2629f4cd7535f4/audio_tokenizer?recursive=false&expand=false")

    def test_public_revision_metadata_does_not_infer_license_clearance(self):
        with scene() as value:
            for document, raw in zip(value.documents, SYNTHETIC):
                info, tree = fixture(document, raw)
                bound = subject.binding(document, info, tree)
                self.assertEqual(bound["document"], document)
                self.assertEqual(bound["original_api_declared_license"], "synthetic-api-declaration")
                self.assertEqual(bound["legal_clearance"], "NOT_ESTABLISHED")
                for change in (dict(sha="0" * 40), dict(id="other/repository"), dict(private=True),
                               dict(private=0), dict(gated=True), dict(gated=0), dict(cardData="bad")):
                    with self.subTest(document=document["id"], change=change), self.assertRaises(ValueError):
                        subject.binding(document, dict(info, **change), tree)

    def test_nested_directory_preserves_repo_relative_path_and_one_selected_text(self):
        with scene() as value:
            document = value.documents[2]
            info, tree = fixture(document, SYNTHETIC[2])
            bound = subject.binding(document, info, tree)
            self.assertEqual(bound["notice"], dict(bytes=len(SYNTHETIC[2]),
                                                  git_blob_sha1=document["git_blob_sha1"]))
            self.assertEqual(bound["document"]["path"], "audio_tokenizer/LICENSE")
            self.assertIn("audio_tokenizer/unselected.gguf", bound["original_directory_paths"])
            for name in ("LICENSE", "other/LICENSE", "audio_tokenizer/deeper/LICENSE"):
                altered = deepcopy(tree)
                altered[0]["path"] = name
                with self.subTest(name=name), self.assertRaises(ValueError):
                    subject.binding(document, info, altered)

    def test_matching_changed_api_and_raw_cannot_replace_fixed_git_oid(self):
        for document in subject.DOCUMENTS:
            raw = b"Different text, with a matching attacker-controlled API row.\n"
            info, tree = fixture(document, raw)
            self.assertNotEqual(tree[0]["oid"], document["git_blob_sha1"])
            with self.subTest(document=document["id"]), self.assertRaises(ValueError):
                subject.binding(document, info, tree)

    def test_missing_target_and_nonordinary_or_large_target_metadata_refuse(self):
        with scene() as value:
            document, raw = value.documents[0], SYNTHETIC[0]
            info, tree = fixture(document, raw)
            candidates = [tree[1:]]
            for change in (dict(size=0), dict(size=True), dict(size=subject.MAX_SMALL + 1),
                           dict(lfs={"oid": "f" * 64}), dict(type="directory"), dict(oid="f" * 64)):
                altered = deepcopy(tree)
                altered[0].update(change)
                candidates.append(altered)
            for candidate in candidates:
                with self.subTest(candidate=candidate[0]), self.assertRaises(ValueError):
                    subject.binding(document, info, candidate)

    def test_tree_duplicates_noncanonical_paths_and_entry_caps_are_refused(self):
        with scene() as value:
            document, raw = value.documents[0], SYNTHETIC[0]
            info, tree = fixture(document, raw)
            for name in ("../README.md", "/README.md", "x\\README.md", "x//README.md",
                         "x/./README.md", "bad\0name"):
                altered = deepcopy(tree)
                altered[-1]["path"] = name
                with self.subTest(name=name), self.assertRaises(ValueError):
                    subject.binding(document, info, altered)
            for candidate in ([], tree + [tree[0]], [None], [dict(path="README.md", type="symlink")]):
                with self.subTest(candidate=candidate), self.assertRaises(ValueError):
                    subject.binding(document, info, candidate)
            with patch.object(subject, "MAX_TREE", 1), self.assertRaises(ValueError):
                subject.binding(document, info, tree)

    def test_raw_notice_git_length_utf8_and_non_lfs_identity(self):
        with scene() as value:
            document, raw = value.documents[0], SYNTHETIC[0]
            info, tree = fixture(document, raw)
            bound = subject.binding(document, info, tree)
            self.assertEqual(subject.notice_identity(document, raw, bound),
                dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                     git_blob_sha1=document["git_blob_sha1"]))
            for altered in (raw + b" ", raw[:-1], b"X" * len(raw)):
                with self.subTest(size=len(altered)), self.assertRaises(ValueError):
                    subject.notice_identity(document, altered, bound)
            for altered in (b"\xff", b"ordinary\0binary", b"version https://git-lfs.github.com/spec/v1\n"):
                other = dict(document, git_blob_sha1=subject.git_blob(altered))
                metadata, rows = fixture(other, altered)
                authority = subject.binding(other, metadata, rows)
                with self.subTest(value=altered), self.assertRaises((ValueError, UnicodeError)):
                    subject.notice_identity(other, altered, authority)
            with self.assertRaises(ValueError):
                subject.notice_identity(value.documents[1], raw, bound)

    def test_complete_four_capture_preserves_each_distinct_text_and_declaration(self):
        with scene() as value:
            originals = {}
            result = subject.collect(originals, value.fetch)
            self.assertEqual(len(value.calls), 20)
            self.assertEqual(len(originals), 20)
            self.assertEqual(len(result["captures"]), 4)
            for index, captured in enumerate(result["captures"]):
                document = value.documents[index]
                path = "notices/" + document["id"] + "/" + document["path"]
                self.assertEqual(originals[path], SYNTHETIC[index])
                self.assertEqual(captured["original"]["path"], path)
                self.assertEqual(captured["binding"]["original_api_declared_license"],
                                 "synthetic-api-declaration")
                self.assertTrue(captured["before_after_bindings_equal"])
                self.assertEqual(captured["api_original_bytes_equal"], {"info": True, "tree": True})
                if index < 2:
                    self.assertEqual(captured["readme"]["original_top_level_license_lines"],
                        ["license: apache-2.0" if index == 0 else "license: cc-by-nc"])
                else:
                    self.assertIsNone(captured["readme"])
            self.assertEqual(result["selected_weights"], [])
            self.assertEqual(result["prior_gguf_notice"], subject.PRIOR_GGUF_NOTICE)
            for key in ("redistribution_rights", "delivery_clearance", "upstream_weight_revision_mapping"):
                self.assertEqual(result[key], "NOT_ESTABLISHED")
            self.assertEqual(result["license_interpretation"], "NOT_PERFORMED")

    def test_changed_after_revision_target_oid_or_card_is_retained_and_refused(self):
        def mutate(kind):
            def change(index, phase, value):
                if index == 2 and phase == "after-info" and kind in ("revision", "card"):
                    if kind == "revision":
                        value["sha"] = "0" * 40
                    else:
                        value["cardData"]["license"] = "changed"
                if index == 2 and phase == "after-tree" and kind == "oid":
                    value[0]["oid"] = "0" * 40
                return value
            return change
        for kind in ("revision", "oid", "card"):
            with self.subTest(kind=kind), scene(mutate=mutate(kind)) as value:
                originals = {}
                with self.assertRaises(ValueError):
                    subject.collect(originals, value.fetch)
                prefix = "api/omnivoice-tokenizer-license/after/"
                self.assertIn(prefix + "info.json", originals)
                self.assertIn(prefix + "tree.json", originals)
                self.assertEqual(originals["notices/omnivoice-tokenizer-license/audio_tokenizer/LICENSE"],
                                 SYNTHETIC[2])
                self.assertEqual(len(value.calls), 15)

    def test_irrelevant_counter_change_is_original_data_not_a_false_binding_change(self):
        def mutate(index, phase, value):
            if phase == "after-info":
                value["downloads"] += 1
            return value
        with scene(mutate=mutate) as value:
            originals = {}
            result = subject.collect(originals, value.fetch)
            for captured in result["captures"]:
                self.assertTrue(captured["before_after_bindings_equal"])
                self.assertEqual(captured["api_original_bytes_equal"], {"info": False, "tree": True})
            self.assertEqual(len(originals), 20)

    def test_partial_failure_keeps_prior_originals_and_rejected_raw_without_later_targets(self):
        changed = SYNTHETIC[2] + b"unadmitted"
        def mutate(index, phase, value):
            return changed if index == 2 and phase == "raw" else value
        with scene(mutate=mutate) as value:
            output = io.StringIO()
            with self.assertRaises(ValueError):
                subject.collect_and_emit(output, fetcher=value.fetch, source=source)
            frames, originals = unpack(output)
            self.assertEqual(len(value.calls), 13)
            self.assertEqual(len(originals), 14)  # 13 originals plus failure capture.
            self.assertEqual(originals["notices/omnivoice-tokenizer-license/audio_tokenizer/LICENSE"], changed)
            self.assertEqual(originals["notices/omnivoice-april-readme/README.md"], SYNTHETIC[0])
            self.assertNotIn("api/omnivoice-tokenizer-license/after/info.json", originals)
            self.assertFalse(any("higgs-tokenizer-license" in path for path in originals))
            record = json.loads(originals["capture.json"])
            self.assertEqual(record["status"], "FAIL")
            self.assertIsNone(record["result"])
            self.assertEqual(frames[-1]["status"], "FAIL")

    def test_fixed_transport_never_copies_tokens_proxies_or_follows_model_urls(self):
        url = subject.URLS[subject.DOCUMENTS[0]["id"]]["info"]
        response, opener = Response(encoded({})), None
        opener = Opener([response])
        with patch.object(subject.urllib.request, "build_opener", return_value=opener) as build, \
                patch.dict(os.environ, {"GITHUB_TOKEN": "excluded", "GH_READ_TOKEN": "excluded",
                                        "HTTP_PROXY": "http://untrusted.invalid"}):
            self.assertEqual(subject.fetch(url, subject.MAX_JSON), encoded({}))
        self.assertTrue(response.closed)
        self.assertEqual(opener.calls[0][2], 25)
        self.assertFalse(any(name.lower() == "authorization" for name in opener.calls[0][1]))
        self.assertEqual(build.call_args.args[0].proxies, {})
        for other in (url.replace(subject.DOCUMENTS[0]["revision"], "main"),
                      "https://huggingface.co/k2-fsa/OmniVoice/resolve/main/model.safetensors",
                      "https://example.org/LICENSE"):
            with self.subTest(url=other), self.assertRaises(ValueError):
                subject.fetch(other, subject.MAX_SMALL)

    def test_nested_raw_redirect_preserves_full_identity_and_closes_both_hops(self):
        document = subject.DOCUMENTS[2]
        url = subject.RAW_URLS[document["id"]]
        target = "https://huggingface.co/api/resolve-cache/models/" + document["repository"] + \
                 "/" + document["revision"] + "/" + document["path"]
        body = io.BytesIO()
        redirect = urllib.error.HTTPError(url, 307, "redirect", {"Location": target}, body)
        response = Response(SYNTHETIC[2], url=target)
        opener = Opener([redirect, response])
        with patch.object(subject.urllib.request, "build_opener", return_value=opener):
            self.assertEqual(subject.fetch(url, subject.MAX_SMALL), SYNTHETIC[2])
        self.assertTrue(body.closed and response.closed)
        self.assertEqual(len(opener.calls), 2)
        for location in (target.replace(document["revision"], "main"),
                         target.replace("audio_tokenizer/LICENSE", "LICENSE"),
                         target.replace("https://huggingface.co", "https://example.org"),
                         target + "#fragment", "https://user:pass@huggingface.co/x"):
            with self.subTest(location=location), self.assertRaises(ValueError):
                subject.checked_redirect(url, location)
        with self.assertRaises(ValueError):
            subject.checked_redirect(subject.URLS[document["id"]]["info"], target)
        first_body, second_body = io.BytesIO(), io.BytesIO()
        first = urllib.error.HTTPError(url, 302, "first", {"Location": target}, first_body)
        second = urllib.error.HTTPError(target, 302, "second", {"Location": target}, second_body)
        with patch.object(subject.urllib.request, "build_opener", return_value=Opener([first, second])):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                subject.fetch(url, subject.MAX_SMALL)
        self.assertIs(caught.exception, second)
        self.assertTrue(first_body.closed and second_body.closed)

    def test_status_encoding_range_pagination_and_body_cap_refuse_and_close(self):
        url = subject.URLS[subject.DOCUMENTS[0]["id"]]["info"]
        candidates = [Response(status=206), Response(headers={"Content-Encoding": "gzip"}),
            Response(headers={"Content-Range": "bytes 0-5/10"}),
            Response(headers={"Link": '<https://huggingface.co/next>; rel="next"'}),
            Response(b"12345")]
        for response in candidates:
            with self.subTest(headers=response.headers), \
                    patch.object(subject.urllib.request, "build_opener", return_value=Opener([response])), \
                    self.assertRaises(ValueError):
                subject.fetch(url, 4)
            self.assertTrue(response.closed)
        for cap in (0, -1, True, subject.MAX_JSON + 1):
            with self.subTest(cap=cap), self.assertRaises(ValueError):
                subject.fetch(url, cap)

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

        class Late(Response):
            def __init__(self, stage, clock):
                super().__init__(b"original", close_error=(
                    OSError("later deadline response close") if stage != "close" else None))
                self.stage, self.clock, self.reads, self.closes = stage, clock, 0, 0
            def read(self, maximum=-1):
                self.reads += 1
                raw = super().read(maximum)
                if (self.stage == "body" and raw) or (self.stage == "eof" and not raw):
                    self.clock[0] = 102.0
                return raw
            def close(self):
                self.closes += 1
                if self.stage == "close":
                    self.clock[0] = 102.0
                super().close()
        for stage in ("body", "eof", "close"):
            clock = [100.0]
            response = Late(stage, clock)
            with self.subTest(stage=stage), patch.object(subject, "DEADLINE", 101.0), \
                    patch.object(subject.time, "monotonic", side_effect=lambda: clock[0]), \
                    self.assertRaises(ValueError) as caught:
                subject.consume(response, subject.MAX_SMALL)
            self.assertIn("deadline expired", str(caught.exception))
            self.assertEqual(response.reads, 1 if stage == "body" else 2)
            self.assertEqual(response.closes, 1)
            self.assertTrue(response.closed)
            if stage != "close":
                self.assertTrue(any("later deadline response close" in note
                                    for note in caught.exception.__notes__))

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

    def test_all_twenty_originals_and_capture_roundtrip_without_rights_promotion(self):
        with scene() as value:
            output = io.StringIO()
            report = subject.collect_and_emit(output, fetcher=value.fetch, source=source)
            frames, originals = unpack(output)
            self.assertEqual(len(value.calls), 20)
            self.assertEqual(len(originals), 21)
            self.assertEqual(report["status"], "CAPTURED_ORIGINALS")
            self.assertEqual(set(report["originals"]), set(originals) - {"capture.json"})
            self.assertEqual(json.loads(originals["capture.json"]), report)
            for path, identity in report["originals"].items():
                raw = originals[path]
                self.assertEqual(identity, dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                                                git_blob_sha1=subject.git_blob(raw)))
            self.assertEqual(frames[-1]["kind"], "notice-capture-complete")
            self.assertEqual(frames[-1]["files"], 21)
            self.assertEqual(frames[-1]["redistribution_rights"], "NOT_ESTABLISHED")
            self.assertEqual(frames[-1]["native_execution"], "NOT_RUN")
            self.assertEqual(frames[-1]["model_download"], "NOT_RUN")

    def test_frame_cap_short_write_and_flush_failure_are_not_silent_success(self):
        output = io.StringIO()
        with self.assertRaises(ValueError):
            subject.emit_frame({"value": "x" * 16384}, output)
        self.assertEqual(output.getvalue(), "")
        class Short:
            flushes = 0
            def write(self, value):
                return len(value) - 1
            def flush(self):
                self.flushes += 1
        short = Short()
        with self.assertRaises(ValueError):
            subject.emit_frame({"kind": "test"}, short)
        self.assertEqual(short.flushes, 0)
        primary = OSError("actual original flush failed")
        class Flush(io.StringIO):
            def flush(self):
                raise primary
        with self.assertRaises(OSError) as caught:
            subject.emit_frame({"kind": "test"}, Flush())
        self.assertIs(caught.exception, primary)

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

    def test_changed_final_source_retains_complete_capture_and_marks_failure(self):
        with scene() as value:
            observed = [source(), dict(commit="f" * 40, tree="e" * 40, clean=True)]
            output = io.StringIO()
            with self.assertRaises(ValueError):
                subject.collect_and_emit(output, fetcher=value.fetch, source=lambda: observed.pop(0))
            frames, originals = unpack(output)
            self.assertEqual(frames[-1]["status"], "FAIL")
            self.assertEqual(frames[-1]["files"], 21)
            record = json.loads(originals["capture.json"])
            self.assertEqual(record["status"], "FAIL")
            self.assertEqual(len(record["result"]["captures"]), 4)
            self.assertEqual(record["upstream_weight_revision_mapping"], "NOT_ESTABLISHED")
            self.assertEqual(record["redistribution_rights"], "NOT_ESTABLISHED")

    def test_complete_collection_has_no_process_received_code_or_unselected_target_execution(self):
        with scene() as value, \
                patch.object(subject.subprocess, "run", side_effect=AssertionError("unexpected process")), \
                patch.object(subject, "fetch", side_effect=AssertionError("unexpected external fetch")):
            report = subject.collect_and_emit(io.StringIO(), fetcher=value.fetch, source=source)
        self.assertEqual(report["received_code_execution"], "NEVER")
        self.assertEqual(report["model_download"], "NOT_RUN")
        self.assertEqual(report["runtime_download"], "NOT_RUN")
        self.assertEqual(len(value.calls), 20)
        for environment in (dict(GITHUB_REPOSITORY="other/repo", GITHUB_REF=subject.BRANCH),
                            dict(GITHUB_REPOSITORY=subject.REPOSITORY, GITHUB_REF="refs/heads/main")):
            with self.subTest(environment=environment), patch.dict(os.environ, environment), \
                    patch.object(subject, "collect_and_emit", side_effect=AssertionError("unapproved entry")):
                with self.assertRaises(ValueError):
                    subject.main()


if __name__ == "__main__":
    unittest.main(verbosity=2)
