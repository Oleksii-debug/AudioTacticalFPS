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

if __name__ == "__main__":
    unittest.main()
