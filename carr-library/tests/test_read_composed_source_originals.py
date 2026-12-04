"""Inert contracts for fixed original source-report collection."""
import base64
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import zipfile

path = Path(__file__).resolve().parents[1] / "scripts/read_composed_source_originals.py"
spec = importlib.util.spec_from_file_location("originals", path)
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)

def reports(platform="linux"):
    identity = {"product": subject.PRODUCT, "control_commit": subject.CONTROL,
                "control_tree": subject.CONTROL_TREE,
                "manifest_sha256": "a" * 64, "driver_sha256": "b" * 64}
    result = {}
    for phase in subject.PHASES:
        row = {"schema": 1, "phase": phase, "source_only": True,
               "status": "NOT_SCHEDULED" if platform == "linux" and phase == "media" else "PASS",
               "identity_before": identity, "identity_after": identity,
               "fixture": "Українська 😀"}
        result[phase + ".json"] = ("\ufeff" + json.dumps(row, ensure_ascii=False) + "\r\n").encode("utf-8")
    return result

def archive(selected, extras=None):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED) as target:
        for name, raw in {**selected, **(extras or {})}.items():
            target.writestr(name, raw)
    raw = stream.getvalue()
    return raw, {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

def binding():
    run = {"id": subject.RUN, "head_sha": subject.CONTROL, "head_branch": subject.BRANCH,
           "run_attempt": subject.ATTEMPT, "status": "completed", "conclusion": "success",
           "event": "push", "path": subject.WORKFLOW, "pull_requests": []}
    jobs = {"total_count": 2, "jobs": [
        {"id": pin["job_id"], "run_id": subject.RUN, "head_sha": subject.CONTROL,
         "name": pin["job_name"], "status": "completed", "conclusion": "success"}
        for pin in subject.PINS.values()]}
    artifacts = {key: {"id": pin["id"], "name": pin["name"], "size_in_bytes": pin["bytes"],
        "digest": "sha256:" + pin["sha256"], "expired": False,
        "workflow_run": {"id": subject.RUN, "head_sha": subject.CONTROL,
                         "head_branch": subject.BRANCH}}
        for key, pin in subject.PINS.items()}
    return run, jobs, artifacts

class OriginalContracts(unittest.TestCase):
    def test_complete_originals_preserve_unicode_bom_crlf_and_every_member_crc(self):
        original = reports()
        raw, pin = archive(original, {"opaque.bin": b"\x00\xffbinary"})
        selected, inventory = subject.read_archive(raw, pin)
        self.assertEqual(selected, original)
        subject.validate_reports("linux", selected)
        self.assertEqual(len(inventory), 8)
        self.assertTrue(all(row["crc_verified"] for row in inventory))
        self.assertEqual(inventory[-1]["sha256"], hashlib.sha256(b"\x00\xffbinary").hexdigest())

    def test_archive_digest_and_missing_phase_are_refused(self):
        raw, pin = archive(reports())
        with self.assertRaisesRegex(ValueError, "authenticated"):
            subject.read_archive(raw, {**pin, "sha256": "0" * 64})
        missing = reports()
        del missing["final.json"]
        raw, pin = archive(missing)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            subject.read_archive(raw, pin)

    def test_unsafe_raw_and_case_ambiguous_member_names_are_refused(self):
        for name in ("../foreign", "/foreign", "part\\foreign", "part//foreign",
                     "Identity.json", "part:foreign"):
            with self.subTest(name=name):
                raw, pin = archive(reports(), {name: b"x"})
                with self.assertRaisesRegex(ValueError, "ambiguous"):
                    subject.read_archive(raw, pin)
        raw, pin = archive(reports(), {"badXname": b"x"})
        raw = raw.replace(b"badXname", b"bad\x00name")
        pin = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            subject.read_archive(raw, pin)

    def test_crc_of_unselected_binary_is_required(self):
        raw, pin = archive(reports(), {"opaque.bin": b"unique-opaque-payload"})
        raw = raw.replace(b"unique-opaque-payload", b"unique-Opaque-payload", 1)
        pin = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        with self.assertRaises(zipfile.BadZipFile):
            subject.read_archive(raw, pin)

    def test_attempt_job_and_artifact_identity_changes_are_refused(self):
        subject.validate_binding(*binding())
        for change in ("attempt", "run_head", "job_outcome", "job_inventory",
                       "artifact_digest", "artifact_owner", "expired"):
            with self.subTest(change=change):
                run, jobs, artifacts = binding()
                if change == "attempt": run["run_attempt"] = 2
                elif change == "run_head": run["head_sha"] = "0" * 40
                elif change == "job_outcome": jobs["jobs"][0]["conclusion"] = "failure"
                elif change == "job_inventory": jobs["jobs"] = jobs["jobs"][:1]
                elif change == "artifact_digest": artifacts["windows"]["digest"] = "sha256:" + "0" * 64
                elif change == "artifact_owner": artifacts["linux"]["workflow_run"]["id"] += 1
                elif change == "expired": artifacts["linux"]["expired"] = True
                with self.assertRaises(ValueError):
                    subject.validate_binding(run, jobs, artifacts)

    def test_original_failure_or_changed_source_cannot_be_promoted(self):
        for change in ("failure", "product", "control_tree", "after", "platform", "scope"):
            with self.subTest(change=change):
                selected = reports()
                row = json.loads(selected["common.json"].decode("utf-8-sig"))
                if change == "failure": row["status"] = "FAIL"
                elif change == "product": row["identity_before"]["product"]["commit"] = "0" * 40
                elif change == "control_tree": row["identity_before"]["control_tree"] = "0" * 40
                elif change == "after": row["identity_after"]["driver_sha256"] = "0" * 64
                elif change == "platform": row["status"] = "NOT_SCHEDULED"
                elif change == "scope": row["source_only"] = False
                selected["common.json"] = json.dumps(row).encode("utf-8")
                with self.assertRaises(ValueError):
                    subject.validate_reports("linux", selected)
        subject.validate_reports("windows", reports("windows"))

    def test_original_write_is_exact_exclusive_and_detects_short_write(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "phase.json"
            raw = b"\xef\xbb\xbf{}\r\n"
            subject.write_raw(path, raw)
            self.assertEqual(path.read_bytes(), raw)
            with self.assertRaises(FileExistsError):
                subject.write_raw(path, b"replacement")
            self.assertEqual(path.read_bytes(), raw)
            handle = mock.MagicMock()
            handle.__enter__.return_value.write.return_value = 1
            with mock.patch.object(Path, "open", return_value=handle):
                with self.assertRaisesRegex(ValueError, "incomplete"):
                    subject.write_raw(Path(directory) / "short.json", raw)

    def test_original_frames_reconstruct_every_byte_in_order(self):
        raw = ("Українська 😀\r\n" * 1600).encode("utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            subject.emit_original("linux/common.json", raw)
        rows = [json.loads(line.removeprefix("RES11_ORIGINAL_JSON "))
                for line in output.getvalue().splitlines()]
        self.assertGreater(len(rows), 1)
        self.assertEqual([row["index"] for row in rows], list(range(len(rows))))
        self.assertTrue(all(row["chunks"] == len(rows) and row["bytes"] == len(raw)
                            and row["sha256"] == hashlib.sha256(raw).hexdigest()
                            and row["path"] == "linux/common.json" for row in rows))
        self.assertEqual(b"".join(base64.b64decode(row["base64"], validate=True) for row in rows), raw)

    def test_bounded_reads_refuse_overflow_and_expired_deadline(self):
        with self.assertRaisesRegex(ValueError, "byte bound"):
            subject.read_bounded(io.BytesIO(b"12345"), 4)
        with mock.patch.object(subject.time, "monotonic", return_value=subject.DEADLINE + 1):
            with self.assertRaisesRegex(ValueError, "deadline"):
                subject.read_bounded(io.BytesIO(b"1"), 4)

    def test_unbound_or_malformed_pins_stop_before_environment_filesystem_git_or_api(self):
        bound = copy.deepcopy(subject.PINS)
        # These values are inert fixtures, never evidence or production pins.
        bound["windows"].update(id=1, bytes=1, sha256="a" * 64)
        with mock.patch.object(subject, "PINS", bound):
            subject.require_artifact_pins()
        changes = (
            ("id", "UNBOUND"), ("id", True), ("id", 0),
            ("bytes", "UNBOUND"), ("bytes", False), ("bytes", -1),
            ("job_id", "UNBOUND"), ("job_id", True), ("job_id", 0),
            ("sha256", "UNBOUND"), ("sha256", "A" * 64),
            ("sha256", "a" * 63), ("sha256", None),
            ("name", "foreign"), ("job_name", "foreign"),
            ("missing_platform", None), ("extra_platform", None),
            ("missing_field", None), ("extra_field", None),
        )
        for field, value in changes:
            with self.subTest(field=field, value=value):
                pins = copy.deepcopy(bound)
                if field == "missing_platform": del pins["windows"]
                elif field == "extra_platform": pins["foreign"] = {}
                elif field == "missing_field": del pins["windows"]["id"]
                elif field == "extra_field": pins["windows"]["foreign"] = True
                else: pins["windows"][field] = value
                with mock.patch.object(subject, "PINS", pins), \
                     mock.patch.dict(subject.os.environ, {}, clear=True), \
                     mock.patch.object(Path, "mkdir") as mkdir, \
                     mock.patch.object(subject, "source_identity") as identity, \
                     mock.patch.object(subject, "read_binding") as binding_read, \
                     mock.patch.object(subject, "open_api") as api, \
                     mock.patch.object(subject.subprocess, "check_output") as child:
                    with self.assertRaisesRegex(ValueError, "UNBOUND or malformed"):
                        subject.main()
                    for operation in (mkdir, identity, binding_read, api, child):
                        operation.assert_not_called()

if __name__ == "__main__":
    unittest.main(verbosity=2)
