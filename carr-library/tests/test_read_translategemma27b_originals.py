"""Complete inert contracts for original TG27 artifact collection."""
import base64
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import struct
import unittest
from unittest import mock
import urllib.error
import zipfile

PATH = Path(__file__).resolve().parents[1] / "scripts/read_translategemma27b_originals.py"
SPEC = importlib.util.spec_from_file_location("tg27_originals", PATH)
subject = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(subject)


def binding():
    run = dict(id=subject.RUN, head_sha=subject.CONTROL, head_branch=subject.SOURCE_BRANCH,
        run_attempt=subject.ATTEMPT, status="completed", conclusion="failure", event="push",
        path=subject.SOURCE_WORKFLOW, pull_requests=[],
        repository=dict(id=subject.REPOSITORY_ID, full_name=subject.REPOSITORY))
    artifact = dict(id=subject.ARTIFACT, name=subject.ARTIFACT_NAME,
        size_in_bytes=subject.ARCHIVE_BYTES, digest="sha256:" + subject.ARCHIVE_SHA256,
        expired=False, workflow_run=dict(id=subject.RUN, head_sha=subject.CONTROL,
            head_branch=subject.SOURCE_BRANCH, repository_id=subject.REPOSITORY_ID,
            head_repository_id=subject.REPOSITORY_ID))
    return run, artifact


def zipped(rows, compression=zipfile.ZIP_STORED):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=compression) as archive:
        for name, raw in rows:
            archive.writestr(name, raw)
    raw = stream.getvalue()
    return raw, dict(expected_bytes=len(raw), expected_sha256=hashlib.sha256(raw).hexdigest())


class TG27OriginalContracts(unittest.TestCase):
    def test_failed_original_run_and_artifact_binding_are_exact(self):
        self.assertEqual(subject.validate_binding(*binding())["original_run_conclusion"], "failure")
        changes = [
            lambda run, asset: run.update(id=subject.RUN + 1),
            lambda run, asset: run.update(run_attempt=2),
            lambda run, asset: run.update(head_sha="0" * 40),
            lambda run, asset: run.update(head_branch="other"),
            lambda run, asset: run.update(status="in_progress"),
            lambda run, asset: run.update(conclusion="success"),
            lambda run, asset: run.update(path="other.yml"),
            lambda run, asset: run.update(event="pull_request"),
            lambda run, asset: run["repository"].update(id=1),
            lambda run, asset: asset.update(id=subject.ARTIFACT + 1),
            lambda run, asset: asset.update(name="other"),
            lambda run, asset: asset.update(size_in_bytes=subject.ARCHIVE_BYTES + 1),
            lambda run, asset: asset.update(digest="sha256:" + "0" * 64),
            lambda run, asset: asset.update(expired=True),
            lambda run, asset: asset["workflow_run"].update(id=subject.RUN + 1),
            lambda run, asset: asset["workflow_run"].update(head_sha="f" * 40),
            lambda run, asset: asset["workflow_run"].update(head_repository_id=1),
        ]
        for change in changes:
            run, artifact = binding()
            change(run, artifact)
            with self.subTest(change=change), self.assertRaises(ValueError):
                subject.validate_binding(run, artifact)

    def test_complete_original_member_bytes_and_digest_are_preserved(self):
        originals = {
            "empty.txt": b"",
            "original.json": "\ufeff{\"мовa\":\"Україна 😀\"}\r\n".encode("utf-8"),
            "opaque.bin": b"\0\xff\xfeoriginal\r\n",
            "nested/": b"",
            "nested/stdout.log": b"unaltered original\n",
        }
        raw, pin = zipped(originals.items(), zipfile.ZIP_DEFLATED)
        selected, inventory = subject.read_archive(raw, **pin)
        self.assertEqual(selected, originals)
        self.assertEqual(len(inventory), len(originals))
        for row in inventory:
            self.assertTrue(row["crc_verified"])
            self.assertEqual(row["sha256"], hashlib.sha256(originals[row["path"]]).hexdigest())
        for data, changed in ((raw + b"x", pin),
                              (raw, dict(pin, expected_sha256="0" * 64)),
                              (bytearray(raw), pin)):
            with self.assertRaisesRegex(ValueError, "authenticated"):
                subject.read_archive(data, **changed)

    def test_crc_of_every_original_member_is_required(self):
        marker = b"last original opaque CRC payload"
        raw, _ = zipped((("source.json", b"{}"), ("opaque.bin", marker)))
        damaged = raw.replace(marker, b"Last original opaque CRC payload", 1)
        pin = dict(expected_bytes=len(damaged), expected_sha256=hashlib.sha256(damaged).hexdigest())
        with self.assertRaises(zipfile.BadZipFile):
            subject.read_archive(damaged, **pin)

    def test_raw_names_aliases_and_nonregular_members_are_refused(self):
        for name in ("../outside", "/absolute", "a\\b", "a//b", "a/./b", "a:b", "control\nname"):
            with self.subTest(name=name):
                raw, pin = zipped(((name, b"data"),))
                with self.assertRaises(ValueError):
                    subject.read_archive(raw, **pin)
        for rows in ((("File.json", b"1"), ("file.json", b"2")),
                     (("e\u0301.txt", b"1"), ("\u00e9.txt", b"2")),
                     (("root", b"1"), ("root/child.json", b"2")),
                     (("root/", b""), ("root", b"2"))):
            raw, pin = zipped(rows)
            with self.assertRaises(ValueError):
                subject.read_archive(raw, **pin)
        link = zipfile.ZipInfo("link.json")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        raw, pin = zipped(((link, b"target"),))
        with self.assertRaises(ValueError):
            subject.read_archive(raw, **pin)
        raw, _ = zipped((("badXname", b"x"),))
        changed = raw.replace(b"badXname", b"bad\0name")
        with self.assertRaises(ValueError):
            subject.read_archive(changed, expected_bytes=len(changed),
                                 expected_sha256=hashlib.sha256(changed).hexdigest())
        raw, _ = zipped((("encrypted.json", b"x"),))
        changed = bytearray(raw)
        struct.pack_into("<H", changed, 6, 1)
        central = changed.index(b"PK\x01\x02")
        struct.pack_into("<H", changed, central + 8, 1)
        changed = bytes(changed)
        with self.assertRaises(ValueError):
            subject.read_archive(changed, expected_bytes=len(changed),
                                 expected_sha256=hashlib.sha256(changed).hexdigest())

    def test_member_count_size_and_total_caps_refuse_without_truncation(self):
        raw, pin = zipped((("one", b"abc"), ("two", b"def")))
        with mock.patch.object(subject, "MAX_MEMBERS", 1), self.assertRaises(ValueError):
            subject.read_archive(raw, **pin)
        with mock.patch.object(subject, "MAX_MEMBER", 2), self.assertRaises(ValueError):
            subject.read_archive(raw, **pin)
        with mock.patch.object(subject, "MAX_EXPANDED", 5), self.assertRaises(ValueError):
            subject.read_archive(raw, **pin)
        selected, _ = subject.read_archive(raw, **pin)
        self.assertEqual(selected, {"one": b"abc", "two": b"def"})

    def test_six_kib_frames_reconstruct_empty_unicode_and_binary_originals(self):
        for raw in (b"", "\ufeffУкраїна 😀\r\n".encode("utf-8") * 1000, bytes(range(256)) * 60):
            output = io.StringIO()
            subject.emit_original("original/opaque.bin", raw, output)
            lines = output.getvalue().splitlines(keepends=True)
            self.assertTrue(all(len(line.encode("ascii")) <= 16384 for line in lines))
            rows = [json.loads(line.removeprefix("RES09_TG27_ORIGINAL ")) for line in lines]
            header, end = rows[0], rows[-1]
            self.assertEqual((header["kind"], end["kind"]), ("file", "complete"))
            self.assertEqual(header["path"], "original/opaque.bin")
            data = rows[1:-1]
            self.assertEqual([row["index"] for row in data], list(range(header["chunks"])))
            decoded = [base64.b64decode(row["base64"], validate=True) for row in data]
            self.assertTrue(all(len(part) <= 6144 for part in decoded))
            self.assertEqual(b"".join(decoded), raw)
            self.assertEqual((end["bytes"], end["sha256"]),
                             (len(raw), hashlib.sha256(raw).hexdigest()))

    def test_frame_errors_and_response_close_preserve_the_original_failure(self):
        class Writer:
            def __init__(self, failure):
                self.failure, self.lines = failure, []
            def write(self, value):
                if self.failure == "write":
                    raise OSError("original write")
                self.lines.append(value)
                return len(value) - (self.failure == "short")
            def flush(self):
                if self.failure == "flush":
                    raise OSError("original flush")
        for phase in ("write", "short", "flush"):
            output = Writer(phase)
            with self.subTest(phase=phase), self.assertRaises((OSError, ValueError)):
                subject.emit_original("original.zip", b"original", output)
            self.assertFalse(any('"kind":"complete"' in line for line in output.lines))
        first = OSError("original read failure")
        response = mock.Mock()
        response.read.side_effect = first
        response.close.side_effect = OSError("later close failure")
        with self.assertRaises(OSError) as caught:
            subject.consume(response, 32)
        self.assertIs(caught.exception, first)
        response.close.assert_called_once()
        self.assertIn("later close failure", " ".join(first.__notes__))

    def test_read_deadline_overflow_and_empty_members_are_bounded(self):
        self.assertEqual(subject.read_bounded(io.BytesIO(b""), 0), b"")
        with self.assertRaisesRegex(ValueError, "byte bound"):
            subject.read_bounded(io.BytesIO(b"12345"), 4)
        with mock.patch.object(subject.time, "monotonic", return_value=subject.DEADLINE + 1):
            with self.assertRaisesRegex(ValueError, "deadline"):
                subject.read_bounded(io.BytesIO(b"1"), 4)
        response = io.BytesIO(b"12345")
        with self.assertRaises(ValueError):
            subject.consume(response, 4)
        self.assertTrue(response.closed)

    def test_signed_artifact_redirect_never_receives_the_repository_token(self):
        location = "https://original.blob.core.windows.net/container/original?sig=inert"
        redirect = urllib.error.HTTPError("https://api.github.com/original", 302, "Found",
            {"Location": location}, io.BytesIO())
        response = io.BytesIO(b"original zip")
        opener = mock.Mock()
        opener.open.side_effect = [redirect, response]
        with mock.patch.dict(os.environ, {"GH_READ_TOKEN": "inert-repository-token"}), \
                mock.patch.object(subject.urllib.request, "build_opener", return_value=opener):
            self.assertEqual(subject.open_api("/actions/artifacts/1/zip", 12), b"original zip")
        requests = [call.args[0] for call in opener.open.call_args_list]
        self.assertEqual(requests[0].get_header("Authorization"), "Bearer inert-repository-token")
        self.assertEqual(requests[1].full_url, location)
        self.assertIsNone(requests[1].get_header("Authorization"))
        self.assertTrue(response.closed)

    def test_redirect_authorities_and_original_api_errors_remain_failures(self):
        locations = ("http://original.blob.core.windows.net/x",
                     "https://unrelated.invalid/x",
                     "https://user@original.blob.core.windows.net/x",
                     "https://original.blob.core.windows.net:444/x",
                     "https://original.blob.core.windows.net/x#fragment")
        for location in locations:
            error = urllib.error.HTTPError("https://api.github.com/original", 302, "Found",
                {"Location": location}, io.BytesIO())
            opener = mock.Mock()
            opener.open.side_effect = error
            with self.subTest(location=location), \
                    mock.patch.dict(os.environ, {"GH_READ_TOKEN": "inert"}), \
                    mock.patch.object(subject.urllib.request, "build_opener", return_value=opener), \
                    self.assertRaises(ValueError):
                subject.open_api("/actions/artifacts/1/zip", 10)
            self.assertEqual(opener.open.call_count, 1)
        error = urllib.error.HTTPError("https://api.github.com/original", 403, "Forbidden", {}, io.BytesIO())
        opener = mock.Mock()
        opener.open.side_effect = error
        with mock.patch.dict(os.environ, {"GH_READ_TOKEN": "inert"}), \
                mock.patch.object(subject.urllib.request, "build_opener", return_value=opener):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                subject.open_api("/actions/runs/1")
        self.assertIs(caught.exception, error)
        self.assertEqual(opener.open.call_count, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
