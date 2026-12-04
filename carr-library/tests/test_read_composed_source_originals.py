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

def synthetic_pins():
    # Test-only positive identities. These are never production pins or proof.
    return {
        platform: {
            "job_id": 1001 + index, "job_name": "Composed source / " + image,
            "id": 2001 + index, "name": "composed-source-" + image + "-" + subject.CONTROL + "-3",
            "bytes": 1, "sha256": ("a" if index == 0 else "b") * 64,
        }
        for index, (platform, image) in enumerate(
            (("linux", "ubuntu-24.04"), ("windows", "windows-2022")))
    }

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

    @mock.patch.object(subject, "RUN", 101)
    @mock.patch.object(subject, "ATTEMPT", 3)
    @mock.patch.object(subject, "PINS", synthetic_pins())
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

    @mock.patch.object(subject, "RUN", 101)
    @mock.patch.object(subject, "ATTEMPT", 3)
    @mock.patch.object(subject, "PINS", synthetic_pins())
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


        for field in ("RUN", "ATTEMPT"):
            for value in ("UNBOUND", True, False, 0, -1, 1.0, None):
                with self.subTest(binding_field=field, value=value):
                    with mock.patch.object(subject, field, value), \
                         mock.patch.object(subject, "PINS", bound), \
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

        # A typed attempt still must agree with both artifact names.
        for platform in ("linux", "windows"):
            with self.subTest(stale_attempt_name=platform):
                pins = copy.deepcopy(bound)
                image = "ubuntu-24.04" if platform == "linux" else "windows-2022"
                pins[platform]["name"] = "composed-source-" + image + "-" + subject.CONTROL + "-1"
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


    def test_final_data_and_empty_eof_must_finish_inside_the_same_absolute_deadline(self):
        class Response:
            def __init__(self, clock, data_tick, eof_tick):
                self.stream = io.BytesIO(b"1234")
                self.clock, self.data_tick, self.eof_tick = clock, data_tick, eof_tick
                self.reads = []
            def read(self, maximum):
                self.reads.append(maximum)
                raw = self.stream.read(maximum)
                self.clock[0] = self.data_tick if raw else self.eof_tick
                return raw
        for label, data_tick, eof_tick, successful, reads in (
                ("within179", 179.0, 179.0, True, 2),
                ("within_budget", 239.5, 239.999, True, 2),
                ("late_final_data", 240.0, 240.0, False, 1),
                ("late_empty_eof", 179.0, 240.0, False, 2),
                ("after_empty_eof", 179.0, 241.0, False, 2)):
            with self.subTest(boundary=label):
                clock = [178.0]
                response = Response(clock, data_tick, eof_tick)
                with mock.patch.object(subject, "DEADLINE", 240.0), \
                     mock.patch.object(subject.time, "monotonic", side_effect=lambda: clock[0]):
                    if successful:
                        self.assertEqual(subject.read_bounded(response, 4), b"1234")
                    else:
                        with self.assertRaisesRegex(ValueError, "deadline"):
                            subject.read_bounded(response, 4)
                self.assertEqual(len(response.reads), reads)
                self.assertTrue(all(0 < maximum <= 5 for maximum in response.reads))
                response.stream.close()

    def test_actual_api_response_close_cannot_hide_read_error_or_admit_late_success(self):
        class Response:
            def __init__(self, clock, *, read_error=None, close_error=None,
                         eof_tick=179.0, close_tick=179.0):
                self.stream = io.BytesIO(b'{"fixed":true}')
                self.clock = clock
                self.read_error, self.close_error = read_error, close_error
                self.eof_tick, self.close_tick = eof_tick, close_tick
                self.closes = 0
            def read(self, maximum):
                if self.read_error is not None:
                    raise self.read_error
                raw = self.stream.read(maximum)
                if not raw:
                    self.clock[0] = self.eof_tick
                return raw
            def close(self):
                self.closes += 1
                self.stream.close()
                self.clock[0] = self.close_tick
                if self.close_error is not None:
                    raise self.close_error
        for label in ("within", "late_close", "read_first", "read_then_close",
                      "close_only", "late_eof_then_close", "read_then_late_close"):
            with self.subTest(boundary=label):
                clock = [178.0]
                primary = RuntimeError("Finite original body read failure.")
                secondary = OSError("Finite response close failure.")
                response = Response(clock,
                    read_error=primary if label in ("read_first", "read_then_close", "read_then_late_close") else None,
                    close_error=secondary if label in ("read_then_close", "close_only", "late_eof_then_close") else None,
                    eof_tick=240.0 if label == "late_eof_then_close" else 179.0,
                    close_tick=240.0 if label in ("late_close", "read_then_late_close", "late_eof_then_close") else 179.0)
                opener = mock.Mock()
                opener.open.return_value = response
                caught = None
                with mock.patch.object(subject, "DEADLINE", 240.0), \
                     mock.patch.object(subject.time, "monotonic", side_effect=lambda: clock[0]), \
                     mock.patch.dict(subject.os.environ, {"GH_READ_TOKEN": "inert-source-token"}), \
                     mock.patch.object(subject.urllib.request, "build_opener", return_value=opener):
                    try:
                        payload = subject.open_api("/actions/runs/" + str(subject.RUN))
                    except BaseException as error:
                        caught = error
                self.assertEqual(response.closes, 1)
                self.assertTrue(response.stream.closed)
                opener.open.assert_called_once()
                request = opener.open.call_args.args[0]
                self.assertEqual(request.full_url, "https://api.github.com/repos/"
                                 + subject.REPOSITORY + "/actions/runs/" + str(subject.RUN))
                self.assertEqual(request.get_header("Authorization"), "Bearer inert-source-token")
                self.assertEqual(opener.open.call_args.kwargs, {"timeout": 25})
                if label == "within":
                    self.assertIsNone(caught)
                    self.assertEqual(payload, b'{"fixed":true}')
                elif label in ("read_first", "read_then_close", "read_then_late_close"):
                    self.assertIs(caught, primary)
                elif label == "close_only":
                    self.assertIs(caught, secondary)
                else:
                    self.assertIsInstance(caught, ValueError)
                    self.assertIn("deadline", str(caught))
                if label in ("read_then_close", "late_eof_then_close"):
                    self.assertTrue(any("Response close also failed: OSError" == note
                                        for note in caught.__notes__))
                if label in ("read_then_late_close", "late_eof_then_close"):
                    self.assertTrue(any("Response close admission also failed: ValueError" == note
                                        for note in caught.__notes__))

    def test_redirect_header_body_is_closed_before_checked_credential_free_archive_read(self):
        from email.message import Message
        class Body:
            def __init__(self, clock, *, tick=179.0, failure=None, raw=b"archive"):
                self.clock, self.tick, self.failure = clock, tick, failure
                self.stream = io.BytesIO(raw)
                self.closes = 0
            def read(self, maximum):
                return self.stream.read(maximum)
            def close(self):
                self.closes += 1
                self.stream.close()
                self.clock[0] = self.tick
                if self.failure is not None:
                    raise self.failure
        for label in ("within", "late_header_close", "header_close_failure", "original_http_failure",
                      "archive_http_failure", "archive_http_then_close"):
            with self.subTest(boundary=label):
                clock = [178.0]
                secondary = OSError("Finite redirect-header close failure.")
                header_body = Body(clock, tick=240.0 if label == "late_header_close" else 179.0,
                    failure=secondary if label in ("header_close_failure", "original_http_failure") else None,
                    raw=b"retained header body")
                archive_body = Body(clock, failure=secondary if label == "archive_http_then_close" else None)
                headers = Message()
                location = "https://owned.blob.core.windows.net/fixed.zip?sig=inert"
                headers["Location"] = location
                original = subject.urllib.error.HTTPError("https://api.github.com/fixed",
                    403 if label == "original_http_failure" else 302,
                    "Finite API response", headers, header_body)
                archive_error = (subject.urllib.error.HTTPError(location, 403,
                    "Finite signed response failure", Message(), archive_body)
                    if label in ("archive_http_failure", "archive_http_then_close") else None)
                requests = []
                def opened(request, *, timeout):
                    self.assertEqual(timeout, 25)
                    requests.append(request)
                    if len(requests) == 1:
                        raise original
                    self.assertEqual(header_body.closes, 1)
                    self.assertTrue(header_body.stream.closed)
                    if label in ("archive_http_failure", "archive_http_then_close"):
                        raise archive_error
                    return archive_body
                opener = mock.Mock()
                opener.open.side_effect = opened
                caught = None
                with mock.patch.object(subject, "DEADLINE", 240.0), \
                     mock.patch.object(subject.time, "monotonic", side_effect=lambda: clock[0]), \
                     mock.patch.dict(subject.os.environ, {"GH_READ_TOKEN": "inert-source-token"}), \
                     mock.patch.object(subject.urllib.request, "build_opener", return_value=opener):
                    try:
                        payload = subject.open_api("/actions/artifacts/1/zip", 7)
                    except BaseException as error:
                        caught = error
                self.assertEqual(header_body.closes, 1)
                self.assertTrue(header_body.stream.closed)
                if label == "within":
                    self.assertIsNone(caught)
                    self.assertEqual(payload, b"archive")
                    self.assertEqual(len(requests), 2)
                    self.assertEqual(requests[1].full_url, location)
                    self.assertIsNone(requests[1].get_header("Authorization"))
                    self.assertEqual(archive_body.closes, 1)
                    self.assertTrue(archive_body.stream.closed)
                elif label in ("archive_http_failure", "archive_http_then_close"):
                    self.assertEqual(len(requests), 2)
                    self.assertEqual(requests[1].full_url, location)
                    self.assertIsNone(requests[1].get_header("Authorization"))
                    self.assertIs(caught, archive_error)
                    self.assertEqual(archive_body.closes, 1)
                    self.assertTrue(archive_body.stream.closed)
                    if label == "archive_http_then_close":
                        self.assertIn("Response close also failed: OSError", caught.__notes__)
                else:
                    self.assertEqual(len(requests), 1)
                    self.assertEqual(archive_body.closes, 0)
                    if label == "original_http_failure":
                        self.assertIs(caught, original)
                        self.assertIn("Response close also failed: OSError", caught.__notes__)
                    elif label == "header_close_failure":
                        self.assertIs(caught, secondary)
                    else:
                        self.assertIsInstance(caught, ValueError)
                        self.assertIn("deadline", str(caught))
                # The unused finite archive fixture is not an acquired response.
                if not archive_body.stream.closed:
                    archive_body.stream.close()

if __name__ == "__main__":
    unittest.main(verbosity=2)
