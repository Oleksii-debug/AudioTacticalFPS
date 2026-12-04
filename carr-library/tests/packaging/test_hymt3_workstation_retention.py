"""Real-file bounds for the public workstation's text-only failure retention."""
from contextlib import closing, redirect_stdout
import base64
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[2] / "scripts/qualify_hymt3_workstation_public.py"


def load_controller():
    spec = importlib.util.spec_from_file_location("canonical_hymt_retention_contract", SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WorkstationRetentionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve(strict=True)
        self.work = self.root / "hymt3-installed-1-1"
        self.work.mkdir()
        self.evidence = self.work / "evidence"
        self.evidence.mkdir()
        self.control = self.root / "control"
        self.control.mkdir()
        self.module = load_controller()
        # Only the disposable CI volume is substituted. The real admission,
        # ordinary-directory traversal, held reads and final rehash all execute.
        volume = {"leaf": self.work.name, "candidates": [{"parent": str(self.root)}]}
        patches = (
            patch.object(self.module, "CONTROL", self.control),
            patch.object(self.module, "allowed_work", return_value=(self.work, volume)),
        )
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def write(self, relative, raw):
        path = self.evidence / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return path

    def run_retention(self):
        with redirect_stdout(io.StringIO()):
            return self.module.retain(self.root, self.work)

    def test_partial_json_and_non_utf8_are_exact_without_database_or_payload(self):
        partial = b'{"status":"FAIL","error":'
        binary_text = b"native stderr\n\xff\xfe\x00"
        self.write("acceptance.json", partial)
        self.write("execution/actual-installed-workstation.stderr.txt", binary_text)
        database = self.evidence / "workstation/en/library/library.sqlite"
        database.parent.mkdir(parents=True)
        with closing(sqlite3.connect(database)) as connection:
            with connection:
                connection.execute("CREATE TABLE notes(text TEXT)")
                connection.execute("INSERT INTO notes VALUES ('retained only in the local library')")
        database_before = database.read_bytes()
        (self.work / "assets").mkdir()
        (self.work / "assets/model.gguf").write_bytes(b"explicit inert model-shaped fixture")
        (self.work / "prepared").mkdir()
        (self.work / "prepared/llama-server.exe").write_bytes(b"explicit inert executable-shaped fixture")

        result = self.run_retention()
        target = self.work / "retained-text"
        receipt = json.loads((target / "text-retention.json").read_bytes())
        self.assertEqual(result["status"], "RETAINED_TEXT_ONLY")
        self.assertFalse(receipt["qualification_inferred_from_retention"])
        self.assertEqual(set(receipt["files"]), {
            "acceptance.json", "execution/actual-installed-workstation.stderr.txt"})
        self.assertEqual((target / "acceptance.json").read_bytes(), partial)
        encoded = json.loads((target / "execution/actual-installed-workstation.stderr.txt.raw.json").read_bytes())
        self.assertEqual(base64.b64decode(encoded["base64"], validate=True), binary_text)
        self.assertEqual(encoded["bytes"], len(binary_text))
        self.assertEqual(encoded["sha256"], hashlib.sha256(binary_text).hexdigest())
        self.assertEqual(database.read_bytes(), database_before)
        self.assertEqual({p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()}, {
            "acceptance.json", "execution/actual-installed-workstation.stderr.txt.raw.json",
            "text-retention.json"})

    def test_an_earlier_held_file_changed_during_later_display_cannot_be_admitted(self):
        original = self.write("acceptance.json", b'{"value":1}')
        self.write("workstation/qualification.json", b'{"status":"FAIL"}')
        stamp = original.stat()
        changed = []

        def display(value, **unused):
            row = json.loads(value)
            if row.get("workstation_original_record") == "workstation/qualification.json" and not changed:
                with original.open("r+b", buffering=0) as stream:
                    stream.write(b'{"value":2}')
                    stream.flush()
                    os.fsync(stream.fileno())
                os.utime(original, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
                changed.append(True)

        with patch.object(self.module, "print", side_effect=display, create=True):
            with self.assertRaisesRegex(ValueError, "held original diagnostic changed"):
                self.module.retain(self.root, self.work)
        self.assertEqual(changed, [True])
        self.assertEqual(original.read_bytes(), b'{"value":2}')
        self.assertFalse((self.work / "retained-text/text-retention.json").exists())

    def test_unexpected_export_is_refused_before_artifact_eligibility(self):
        self.write("acceptance.json", b'{"status":"FAIL"}')
        unexpected = self.write("workstation/en/exports/derivative/unrelated.bin", b"inert unrelated bytes")
        before = unexpected.read_bytes()
        with self.assertRaisesRegex(ValueError, "unexpected derivative"):
            self.run_retention()
        self.assertEqual(unexpected.read_bytes(), before)
        self.assertFalse((self.work / "retained-text/text-retention.json").exists())

    def test_an_existing_retention_directory_is_never_replaced(self):
        self.write("acceptance.json", b'{"status":"FAIL"}')
        target = self.work / "retained-text"
        target.mkdir()
        marker = target / "original.txt"
        marker.write_bytes(b"earlier evidence must survive")
        with self.assertRaisesRegex(ValueError, "Never replace"):
            self.run_retention()
        self.assertEqual(marker.read_bytes(), b"earlier evidence must survive")
        self.assertEqual([path.name for path in target.iterdir()], ["original.txt"])


if __name__ == "__main__":
    unittest.main()
