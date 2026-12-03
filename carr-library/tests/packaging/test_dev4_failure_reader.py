"""Refuse any private exception detail in the data-only failure reader's public summary."""
import importlib.util
import json
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parents[2] / "scripts/inspect_dev4_native_failure.py"
spec = importlib.util.spec_from_file_location("dev4_failure_summary_contracts", PATH)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class PublicFailureSummaryContracts(unittest.TestCase):
    def test_private_error_text_and_endpoint_never_escape(self):
        secret = "Bearer PRIVATE_TOKEN https://private.invalid/?signature=SECRET D:/owner/private-profile"
        value = module.failure_summary(ValueError(secret))
        raw = json.dumps(value)
        self.assertNotIn(secret, raw)
        self.assertNotIn("PRIVATE_TOKEN", raw)
        self.assertNotIn("private.invalid", raw)
        self.assertEqual(value["code"], "bounded_inspection_error")

    def test_only_explicit_transport_codes_are_admitted(self):
        self.assertEqual(module.failure_summary(ValueError("http_403"))["code"], "http_403")
        self.assertEqual(module.failure_summary(ValueError("http_403 private content"))["code"],
                         "bounded_inspection_error")

    def test_private_class_and_stage_names_are_closed(self):
        private_error = type("PRIVATE_PROFILE_NAME", (Exception,), {})
        original = module.STAGE
        try:
            module.STAGE = "PRIVATE_OWNER_PATH"
            value = module.failure_summary(private_error("private"))
        finally:
            module.STAGE = original
        self.assertEqual(value["stage"], "source")
        self.assertEqual(value["error_kind"], "other_error")
        self.assertNotIn("PRIVATE_PROFILE_NAME", json.dumps(value))
        self.assertNotIn("PRIVATE_OWNER_PATH", json.dumps(value))

    def test_only_public_reader_line_is_returned(self):
        try:
            module.inspect(Path("deliberately-nonexistent-contract-file.zip"), None)
        except FileNotFoundError as error:
            value = module.failure_summary(error)
        self.assertIs(type(value["public_reader_source_line"]), int)
        self.assertGreater(value["public_reader_source_line"], 0)
        self.assertNotIn("filename", value)
        self.assertNotIn("traceback", value)
        self.assertEqual(value["code"], "bounded_inspection_error")

    def test_external_stack_does_not_disclose_its_file(self):
        try:
            raise KeyError("PRIVATE_CATALOGUE_MEMBER")
        except KeyError as error:
            value = module.failure_summary(error)
        self.assertEqual(value["public_reader_source_line"], 0)
        self.assertNotIn("PRIVATE_CATALOGUE_MEMBER", json.dumps(value))

class OriginalBootstrapInventoryContracts(unittest.TestCase):
    def setUp(self):
        self.value = {"candidate_settings":{"worker":"runtime/nvda_worker.py"},
            "archive_prefix":"original/", "files":[
                {"path":"original/runtime/nvda_worker.py","bytes":20606,"sha256":"a"*64},
                {"path":"original/runtime/windows_runtime.py","bytes":1474,"sha256":"b"*64},
                {"path":"original/unrelated-private-model","bytes":9,"sha256":"c"*64}]}

    def test_only_exact_two_identities_are_copied_without_mutation(self):
        before = json.dumps(self.value, sort_keys=True)
        result = module.bootstrap_inventory(self.value)
        self.assertEqual(set(result), {"worker","bootstrap"})
        self.assertEqual(result["bootstrap"]["sha256"], "b"*64)
        self.assertNotIn("unrelated-private-model", json.dumps(result))
        result["bootstrap"]["sha256"] = "d"*64
        self.assertEqual(json.dumps(self.value, sort_keys=True), before)

    def test_missing_or_duplicate_source_is_refused(self):
        for duplicate in (False, True):
            with self.subTest(duplicate=duplicate):
                value = json.loads(json.dumps(self.value))
                if duplicate:
                    value["files"].append(dict(value["files"][1]))
                else:
                    value["files"].pop(1)
                with self.assertRaisesRegex(ValueError,"private_dev4_inspection_refused"):
                    module.bootstrap_inventory(value)

    def test_nonordinary_worker_path_is_refused(self):
        for path in ("../runtime/nvda_worker.py","/runtime/nvda_worker.py",
                     "runtime\\\\nvda_worker.py","runtime/other.py"):
            with self.subTest(path=path):
                value = json.loads(json.dumps(self.value))
                value["candidate_settings"]["worker"] = path
                with self.assertRaisesRegex(ValueError,"private_dev4_inspection_refused"):
                    module.bootstrap_inventory(value)

    def test_malformed_source_identity_is_refused(self):
        for field, bad in (("bytes",True),("bytes",0),("bytes",1024**2+1),
                           ("sha256","A"*64),("sha256","a"*63),("sha256",None)):
            with self.subTest(field=field,bad=bad):
                value = json.loads(json.dumps(self.value))
                value["files"][1][field] = bad
                with self.assertRaisesRegex(ValueError,"private_dev4_inspection_refused"):
                    module.bootstrap_inventory(value)


if __name__ == "__main__":
    unittest.main()
