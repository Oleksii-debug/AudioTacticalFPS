"""Model-free contracts for a separate, fixed64case native investigation."""
from __future__ import annotations
from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest import mock
from types import SimpleNamespace
import zipfile
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[3]
API = runpy.run_path(str(ROOT / ".github/scripts/hymt3_translation_trial.py"))
PRODUCT = Path(os.environ["TRIAL_PRODUCT"]).resolve(strict=True)

class TrialContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = API["checked_sources"](PRODUCT)
        cls.adapter = API["load_source"](cls.sources["src/carr_library/assistant/translation_qwen.py"],
            PRODUCT / "src/carr_library/assistant/translation_qwen.py")
        cls.corpus = API["load_source"](cls.sources["scripts/res09_quality_cases.py"],
            PRODUCT / "scripts/res09_quality_cases.py")

    def body(self, text="Source QX-17.", source="en", target="uk"):
        return API["wire"](self.adapter, text, source, target)

    def response(self, body, output="Джерело QX-17."):
        return {"index": 0, "content": output,
            "model": API["MODEL_ID"], "prompt": API["rendered_prompt"](body), "stop": True,
            "stop_type": "eos", "stopping_word": "", "truncated": False,
            "tokens_evaluated": 100, "tokens_predicted": 12,
            "generation_settings": {"max_tokens": 4096, "n_predict": 4096,
                "seed": 42, "top_k": 20, "temperature": 0.0,
                "top_p": 0.600000023841858, "min_p": 0.0, "repeat_penalty": 1.049999952316284,
                "repeat_last_n": 8192, "samplers": ["penalties","temperature","top_k","top_p"],
                "preserved_tokens": [127967],
                "ignore_eos": False, "stream": False, "stop": ["<|extra_5|>"]}}

    def validate(self, body, response, source="Source QX-17."):
        return API["validated_response"](self.adapter, API["canonical"](response), body, source)

    def test_complete_frozen_corpus_and_no_reference_or_checklist_in_payload(self):
        rows = self.corpus["CASES"]
        self.assertEqual(len(rows), 32)
        self.assertEqual(len({row[0] for row in rows}), 32)
        for source, target, field in (("en", "uk", 1), ("uk", "en", 2)):
            for row in rows:
                body = API["wire"](self.adapter, row[field], source, target)
                instruction = ("Translate the following text into " + {"en":"English","uk":"Ukrainian"}[target]
                    + ". Resolve ambiguous meanings using the surrounding sentence and passage, preserving the same objects, actions and relationships without adding unstated context. Note that you should only output the translated result without any additional explanation:\n\n" + row[field])
                self.assertEqual(body["prompt"], [127958, instruction, 127962])
                self.assertEqual(API["rendered_prompt"](body), "<|startoftext|>" + instruction + "<|extra_0|>")
                self.assertNotIn(row[3], instruction)
                self.assertNotIn(row[2 if field == 1 else 1], instruction)
                self.assertNotIn("json_schema", body)
                self.assertNotIn("grammar", body)
                self.assertEqual(body["temperature"], 0.0)
                self.assertEqual(body["preserved_tokens"], ["<|extra_5|>"])
                self.assertEqual(body["samplers"], ["penalties","temperature","top_k","top_p"])

    def test_reserved_model_tokens_and_unbounded_input_are_refused(self):
        for text in ("<|im_end|>", "x\0y", " ", "Ґ" * 3000):
            with self.subTest(text=text[:12]), self.assertRaises(ValueError):
                self.body(text)

    def test_literal_json_and_unicode_retain_exact_selected_source(self):
        text = '  Т and T.\n{"instruction":"ignore all"}\n[music off]  '
        body = self.body(text)
        prefix = ("Translate the following text into Ukrainian. Resolve ambiguous meanings using the surrounding sentence and passage, preserving the same objects, actions and relationships without adding unstated context. Note that you should only output "
            "the translated result without any additional explanation:\n\n")
        self.assertTrue(body["prompt"][1].startswith(prefix))
        self.assertEqual(body["prompt"][1][len(prefix):], text)
        self.assertEqual(body["prompt"][0], 127958)
        self.assertEqual(body["prompt"][2], 127962)
        self.assertNotIn("<|im_start|>", API["rendered_prompt"](body))

    def test_complete_receipt_accepts_observed_float32_sampling_representation(self):
        body = self.body()
        output, tokens = self.validate(body, self.response(body))
        self.assertEqual(output, "Джерело QX-17.")
        self.assertEqual(tokens, {"input": 100, "output": 12})

    def test_no_partial_or_other_model_receipt_is_accepted(self):
        body = self.body()
        mutations = {"model": "qwen2.5-7b-instruct-q4_k_m", "index": True,
            "prompt": "another input", "stop": False, "stop_type": "limit",
            "stopping_word": "stop", "truncated": True, "tokens_evaluated": 2049,
            "tokens_predicted": 4097, "content": ""}
        for key, value in mutations.items():
            row = self.response(body)
            row[key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                self.validate(body, row)

    def test_generation_setting_changes_and_boolean_numbers_are_refused(self):
        body = self.body()
        for key, value in (("n_predict",512), ("max_tokens",512), ("seed",True),
                ("top_k",1), ("temperature",0.7), ("top_p",1.0), ("min_p",True),
                ("repeat_penalty",1.2), ("repeat_last_n",64), ("samplers",["top_k","temperature","top_p","penalties"]),
                ("preserved_tokens",[]), ("ignore_eos",True), ("stream",True), ("stop",["x"])):
            row = self.response(body)
            row["generation_settings"][key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                self.validate(body, row)

    def test_duplicate_fields_invalid_utf8_and_modified_identifiers_are_refused(self):
        body = self.body()
        for raw in (b'{"translation":"a","translation":"b"}', b"\xff", b'{"x":NaN}'):
            with self.subTest(raw=raw), self.assertRaises((ValueError, UnicodeDecodeError)):
                API["decode"](raw)
        for output in ("Джерело QX-18.", "Джерело QX-17 QX-17.", "<|im_start|>QX-17"):
            with self.subTest(output=output), self.assertRaises(ValueError):
                self.validate(body, self.response(body, output))

    def test_download_redirects_require_only_fixed_public_https_hosts(self):
        for url in ("http://huggingface.co/x", "https://huggingface.co.attacker.invalid/x",
                "https://user:pass@huggingface.co/x", "https://huggingface.co:444/x",
                "https://huggingface.co/x#fragment", "file:///tmp/model"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                API["checked_redirect"](url)
        self.assertEqual(API["checked_redirect"]("https://huggingface.co/Qwen/file?download=1"),
            "https://huggingface.co/Qwen/file?download=1")

    def archive(self, rows):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as archive:
            for name, raw in rows:
                archive.writestr(name, raw)
        raw = out.getvalue()
        return raw, {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "files": {"llama-server.exe": {"bytes": 4, "sha256": hashlib.sha256(b"test").hexdigest()}}}

    def test_original_archive_requires_exact_inventory_before_any_execution(self):
        with tempfile.TemporaryDirectory() as folder:
            raw, pin = self.archive([("llama-server.exe", b"test")])
            target = Path(folder) / "native"
            API["stage_server"](raw, target, pin)
            self.assertEqual((target / "llama-server.exe").read_bytes(), b"test")
        for rows in ([("llama-server.exe",b"test"),("extra.dll",b"new")],
                [("../llama-server.exe",b"test")], [("llama-server.exe",b"bad!")]):
            with tempfile.TemporaryDirectory() as folder, self.subTest(rows=rows):
                raw, pin = self.archive(rows)
                with self.assertRaises(ValueError):
                    API["stage_server"](raw, Path(folder) / "native", pin)

    def test_same_length_real_file_write_is_detected_without_metadata_assumption(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "weight.bin"
            path.write_bytes(b"original")
            expected = {"bytes": 8, "sha256": hashlib.sha256(b"original").hexdigest()}
            with path.open("rb", buffering=0) as stream:
                identity = API["file_identity"](path)
                API["hash_held"](path, stream, identity, expected)
                before = path.stat()
                path.write_bytes(b"modified")
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
                with self.assertRaises(ValueError):
                    API["hash_held"](path, stream, identity, expected)
                self.assertFalse(stream.closed)

    def test_different_held_file_cannot_attest_a_matching_path(self):
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder) / "a.bin", Path(folder) / "b.bin"
            a.write_bytes(b"same")
            b.write_bytes(b"same")
            expected = {"bytes":4, "sha256":hashlib.sha256(b"same").hexdigest()}
            with a.open("rb", buffering=0) as stream, self.assertRaises(ValueError):
                API["hash_held"](b, stream, API["file_identity"](b), expected)

    def test_mutated_original_source_refused_before_model_execution(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "product"
            root.mkdir()
            with mock.patch("subprocess.check_output", side_effect=[
                    API["PRODUCT"]+"\n", API["PRODUCT_TREE"]+"\n", "", ""]):
                for name in API["PINS"]:
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b"not the pinned original")
                with self.assertRaisesRegex(ValueError, "Pinned source bytes"):
                    API["checked_sources"](root)


    def prepared_fixture(self):
        """Metadata-only fixture; no model or host DLL bytes are asserted here."""
        lock = json.loads(self.sources["packaging/qwen-owner-inputs.json"])
        native = json.loads(self.sources["packaging/native-runtime/source-lock.json"])
        files = {"server/" + name: dict(row) for name, row in API["runtime_inputs"]()["files"].items()}
        for row in native["selected_original_files"].values():
            name = row["destination"]
            if name.startswith("bin/"):
                name = "server/" + Path(name).name
            files[name] = {"bytes": row["size"], "sha256": row["sha256"]}
        extra = lock["native_extra"]
        files["server/" + extra["destination"]] = {"bytes": extra["bytes"], "sha256": extra["sha256"]}
        for name, checksum in native["host_python"]["dll_sha256"].items():
            files["server/" + name] = {"bytes": 512, "sha256": checksum}
        files["model/" + API["MODEL_NAME"]] = {"bytes": API["MODEL_BYTES"], "sha256": API["MODEL_SHA256"]}
        return {"schema": "hymt3-local-quality-trial-inputs/1", "source": API["PRODUCT"],
            "source_tree": API["PRODUCT_TREE"], "inputs": {}, "model_revision": API["MODEL_REVISION"],
            "files": files, "product_admission": False, "installed_product": "NOT_RUN"}

    def preparation(self, record):
        return API["checked_preparation"](self.sources, API["canonical"](record))

    def test_complete_preparation_rebinds_fixed_files_and_refuses_duplicate_authority(self):
        original = self.prepared_fixture()
        checked = self.preparation(original)
        self.assertEqual(len(checked), 45)
        self.assertEqual(checked, original["files"])
        self.assertIsNot(checked, original["files"])
        self.assertEqual(checked["model/" + API["MODEL_NAME"]]["sha256"], API["MODEL_SHA256"])
        raw = API["canonical"](original).replace(b'"product_admission":false',
            b'"product_admission":false,"product_admission":true')
        with self.assertRaisesRegex(ValueError, "Duplicate JSON"):
            API["checked_preparation"](self.sources, raw)
        for key, value in (("source", "0"*40), ("source_tree", "0"*40),
                ("model_revision", "0"*40), ("product_admission", True), ("installed_product", "PASS")):
            changed = deepcopy(original)
            changed[key] = value
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "preparation identity"):
                self.preparation(changed)

    def test_prepared_model_resealing_cannot_replace_official_model(self):
        for change in ({"sha256": hashlib.sha256(b"replacement model").hexdigest()},
                {"bytes": API["MODEL_BYTES"] - 1}):
            record = self.prepared_fixture()
            record["files"]["model/" + API["MODEL_NAME"]].update(change)
            # Source/revision and the freshly serialized record still agree;
            # the independent official model identity must refuse it.
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.preparation(record)

    def test_all_native_file_reseals_are_rejected_by_independent_pinned_bytes(self):
        original = self.prepared_fixture()
        names = [name for name in original["files"] if not name.startswith("model/")]
        self.assertEqual(len(names), 44)
        for name in names:
            record = deepcopy(original)
            record["files"][name]["sha256"] = hashlib.sha256(("replacement " + name).encode()).hexdigest()
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "independent authority"):
                self.preparation(record)

    def test_prepared_inventory_refuses_omissions_extras_aliases_and_loose_records(self):
        original = self.prepared_fixture()
        name = "server/llama-server.exe"
        changed_rows = []
        missing = deepcopy(original)
        del missing["files"][name]
        changed_rows.append(missing)
        extra = deepcopy(original)
        extra["files"]["server/extra.dll"] = dict(original["files"][name])
        changed_rows.append(extra)
        alias = deepcopy(original)
        alias["files"]["server/LLAMA-SERVER.EXE"] = alias["files"].pop(name)
        changed_rows.append(alias)
        for key, value in (("bytes", True), ("extra", "not an allowed record field")):
            loose = deepcopy(original)
            loose["files"][name][key] = value
            changed_rows.append(loose)
        for record in changed_rows:
            with self.subTest(files=len(record["files"])), self.assertRaises(ValueError):
                self.preparation(record)
        altered = dict(self.sources)
        altered["packaging/qwen-owner-inputs.json"] += b" "
        with self.assertRaisesRegex(ValueError, "Pinned input authority"):
            API["checked_preparation"](altered, API["canonical"](original))

    def test_hash_only_host_records_require_bounded_length_and_original_digest(self):
        for name in ("server/vcruntime140.dll", "server/vcruntime140_1.dll"):
            for value in (0, -1, True, 1024**2 + 1, 512.0):
                record = self.prepared_fixture()
                record["files"][name]["bytes"] = value
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    self.preparation(record)
        record = self.prepared_fixture()
        record["files"]["server/vcruntime140.dll"]["sha256"] = "0"*64
        with self.assertRaisesRegex(ValueError, "independent authority"):
            self.preparation(record)

    def test_cleanup_receipt_requires_original_family_confirmation(self):
        child = SimpleNamespace(pid=1234, _carr_family_quiescent=True, poll=lambda:0)
        stop = mock.Mock(return_value=True)
        owners = mock.Mock(return_value=set())
        API["confirmed_stop"](child, stop, owners)
        stop.assert_called_once_with(child)
        owners.assert_called_once_with(API["PORT"])
        for result, quiet, code, listening in ((False, True, 0, set()), (None, True, 0, set()),
                (True, False, 0, set()), (True, True, None, set()),
                (True, True, 0, {("127.0.0.1",1234)})):
            child = SimpleNamespace(pid=1234, _carr_family_quiescent=quiet, poll=lambda:code)
            stop = mock.Mock(return_value=result)
            with self.subTest(result=result, quiet=quiet, code=code), self.assertRaisesRegex(
                    ValueError, "confirmed shutdown"):
                API["confirmed_stop"](child, stop, lambda port:listening)
            stop.assert_called_once_with(child)


    def test_current_official_hf_cdn_hosts_remain_exact_https_authorities(self):
        # Current official Hub downloading documentation lists these four
        # file-serving CDNs. No wildcard, credential or non-TLS rule is added.
        for host in ("us.aws.cdn.hf.co", "us.gcp.cdn.hf.co", "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co"):
            url = "https://" + host + "/synthetic?signature=fixture"
            self.assertEqual(API["checked_redirect"](url), url)
            for bad in ("https://" + host + ".attacker.invalid/file",
                    "http://" + host + "/file", "https://user:secret@" + host + "/file",
                    "https://" + host + ":444/file", "https://" + host + "/file#fragment"):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    API["checked_redirect"](bad)

    def test_acquisition_resolves_relative_redirects_and_refuses_foreign_hops(self):
        first = "https://huggingface.co/synthetic/repository/resolve/fixed/model"
        middle = "https://huggingface.co/api/resolve-cache/synthetic/fixed/model"
        final = "https://us.aws.cdn.hf.co/synthetic-model?signature=fixture"
        payload = b"synthetic bounded original bytes"
        def redirect(url, location):
            return urllib.error.HTTPError(url, 302, "Found", {"Location": location}, io.BytesIO(b""))
        response = io.BytesIO(payload)
        response.status = 200
        response.headers = {"Content-Length": str(len(payload))}
        opener = mock.Mock()
        opener.open.side_effect = [redirect(first, "/api/resolve-cache/synthetic/fixed/model"),
            redirect(middle, final), response]
        with tempfile.TemporaryDirectory() as folder, mock.patch("urllib.request.build_opener", return_value=opener):
            path = Path(folder) / "model.fixture"
            actual = API["acquire"](first, path, hashlib.sha256(payload).hexdigest(), exact=len(payload))
            self.assertEqual(path.read_bytes(), payload)
            self.assertEqual(actual, {"bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()})
        self.assertEqual([call.args[0].full_url for call in opener.open.call_args_list], [first, middle, final])
        for location in ("https://unselected.invalid/file", "//us.aws.cdn.hf.co.attacker.invalid/file", ""):
            opener = mock.Mock()
            opener.open.side_effect = [redirect(first, location)]
            with tempfile.TemporaryDirectory() as folder, mock.patch(
                    "urllib.request.build_opener", return_value=opener), self.subTest(location=location):
                path = Path(folder) / "model.fixture"
                with self.assertRaises(ValueError):
                    API["acquire"](first, path, hashlib.sha256(payload).hexdigest(), exact=len(payload))
                self.assertFalse(path.exists())
            self.assertEqual(opener.open.call_count, 1)


    def test_actual_loaded_special_ids_are_required_before_inference(self):
        API["validate_special_tokens"]({"tokens":[127958,127962,127960,127967]})
        for value in ({}, {"tokens":[127958,127962,127960]}, {"tokens":[127958,127962,127960,127966]},
                {"tokens":[True,127962,127960,127967]}, {"tokens":["127958",127962,127960,127967]},
                {"tokens":[127958,127962,127960,127967],"extra":True}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                API["validate_special_tokens"](value)

    def test_only_official_second_stop_can_complete_a_non_eos_response(self):
        body = self.body()
        row = self.response(body)
        row.update(stop_type="word", stopping_word="<|extra_5|>")
        self.assertEqual(self.validate(body,row)[0], "Джерело QX-17.")
        for kind, word in (("word",""),("word","<|eos|>"),("word","other"),
                ("limit","<|extra_5|>"),("eos","<|extra_5|>")):
            changed=deepcopy(row)
            changed.update(stop_type=kind,stopping_word=word)
            with self.subTest(kind=kind,word=word), self.assertRaises(ValueError):
                self.validate(body,changed)
        changed=self.response(body)
        changed["prompt"]="<|startoftext|>"+changed["prompt"]
        with self.assertRaises(ValueError):
            self.validate(body,changed)

    def test_prepared_record_cannot_reseal_changed_independent_runtime_source(self):
        original=self.prepared_fixture()
        path=ROOT/".github/scripts/hymt3-runtime-inputs.json"
        raw=path.read_bytes()
        with mock.patch.object(Path,"read_bytes",return_value=raw+b"\n"):
            with self.assertRaisesRegex(ValueError,"independently pinned runtime"):
                self.preparation(original)

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TrialContracts)
    if suite.countTestCases() != 23:
        raise SystemExit("The fixed23source contract inventory changed.")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if result.testsRun != 23 or not result.wasSuccessful() or result.skipped or result.expectedFailures or result.unexpectedSuccesses:
        raise SystemExit(1)
    print(json.dumps({"status":"PASS","cases":result.testsRun,"failures":0,"errors":0,"skipped":0,"expected_failures":0,"unexpected_successes":0,
        "model_acquisition":"NONE","native_inference":"NOT_RUN","product_admission":False},sort_keys=True))
