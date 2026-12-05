"""Whole offline contracts for the fixed public core artifact collector.

All HTTP bytes, API responses and ZIPs below are finite local fixtures. The real
public3de HTTP response/socket wrappers, CRC reader, source checkout and framed
writer are exercised. No network, native installer, model or artifact is acquired.
"""
from __future__ import annotations

import base64
from contextlib import ExitStack
import copy
import hashlib
import http.client
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import struct
import sys
import tempfile
import time
import unittest
from unittest import mock
import urllib.error
import zipfile

PATH = Path(__file__).resolve().parents[2] / "scripts/collect_public_core_inno_originals.py"
SPEC = importlib.util.spec_from_file_location("public_core_original_collector", PATH)
c = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(c)
RUN_WINDOW = None


class RawSocket:
    def __init__(self, raw):
        self.stream = io.BytesIO(raw)
        self.timeouts = []
        self.closed = False

    def makefile(self, mode, buffering=None):
        if (mode, buffering) != ("rb", 0):
            raise AssertionError("Use the real read-only raw socket file.")
        return self.stream

    def settimeout(self, value):
        if not 0 < value <= 15:
            raise AssertionError("The actual remaining socket timeout was not bounded.")
        self.timeouts.append(value)

    def close(self):
        self.closed = True


class FiniteWindow:
    def __init__(self, callback=None):
        self.deadline = time.monotonic() + 240
        self.callback = callback
        self.calls = 0

    def check(self):
        self.calls += 1
        if self.callback is not None:
            self.callback(self.calls)

    def remaining(self, maximum=15):
        self.check()
        return min(maximum, 7.5)


class Fixture:
    def __init__(self):
        self.stack = ExitStack()
        self.temporary = self.stack.enter_context(tempfile.TemporaryDirectory(prefix="core-originals-"))
        self.root = Path(self.temporary).resolve()
        self.window = RUN_WINDOW if RUN_WINDOW is not None else c.Window()
        self.http_stack = self.stack.enter_context(ExitStack())
        self.opener = self.http_stack.enter_context(c.http_source(self.window))
        self.helper = sys.modules["_public_core_original_http_owner"]

    def close(self):
        self.stack.close()
        self.window.check()

    def response(self, body, *, status=200, headers=None, window=None):
        values = [("Content-Length", str(len(body)))] if headers is None else headers
        wire = ("HTTP/1.1 " + str(status) + " finite\r\n"
                + "".join(name + ": " + value + "\r\n" for name, value in values)
                + "\r\n").encode("ascii") + body
        sock = RawSocket(wire)
        active = self.window if window is None else window
        response = self.helper._DownloadResponse(sock, method="GET", deadline=active.deadline)
        response.begin()
        return response, sock

    def archive(self, selected, *, directories=False, compression=zipfile.ZIP_STORED):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", compression=compression) as target:
            if directories:
                for name in c.DIRECTORIES:
                    row = zipfile.ZipInfo(name)
                    row.external_attr = (stat.S_IFDIR | 0o755) << 16
                    target.writestr(row, b"")
            items = selected.items() if isinstance(selected, dict) else selected
            for name, raw in items:
                target.writestr(name, raw)
        return stream.getvalue()

    def pin(self, raw):
        return {**c.ARTIFACT, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

    def read(self, raw):
        with mock.patch.object(c, "ARTIFACT", self.pin(raw)):
            return c.read_archive(raw, self.window)

    def binding(self):
        run = dict(id=c.SOURCE["run_id"], run_attempt=c.SOURCE["run_attempt"],
            head_sha=c.SOURCE["commit"], head_branch=c.SOURCE["branch"],
            path=c.SOURCE["workflow"], event="push", status="completed", conclusion="success",
            pull_requests=[], repository=dict(full_name=c.REPOSITORY))
        jobs = dict(total_count=1, jobs=[dict(id=c.SOURCE["job_id"], run_id=c.SOURCE["run_id"],
            head_sha=c.SOURCE["commit"], name=c.SOURCE["job_name"], status="completed", conclusion="success")])
        artifact = dict(id=c.ARTIFACT["id"], name=c.ARTIFACT["name"], size_in_bytes=c.ARTIFACT["bytes"],
            digest="sha256:" + c.ARTIFACT["sha256"], expired=False,
            workflow_run=dict(id=c.SOURCE["run_id"], head_sha=c.SOURCE["commit"],
                              head_branch=c.SOURCE["branch"]))
        return run, jobs, artifact

    def collector(self):
        return dict(repository=c.REPOSITORY, commit="a"*40, tree="b"*40,
                    run_id="101", run_attempt="1", branch=c.BRANCH, workflow=c.WORKFLOW,
                    files=[dict(path=c.HTTP_SOURCE, git_blob=c.FIXED_SOURCES[c.HTTP_SOURCE])])

    def manifest(self, selected):
        return c.build_manifest(selected, [], self.collector())

    def frames(self, text):
        rows = []
        for line in text.splitlines():
            prefix, raw = line.split(" ", 1)
            if prefix not in c.PREFIXES:
                raise AssertionError("Unknown fixture frame.")
            rows.append((prefix, json.loads(raw)))
        return rows


class CoreOriginalContracts(unittest.TestCase):
    def setUp(self):
        self.f = Fixture()

    def tearDown(self):
        self.f.close()

    def test_actual_producer_paths_and_public_http_source_remain_exact(self):
        name = "finite_original_native_producer"
        path = c.ROOT / "carr-library/scripts/qualify_public_core_inno.py"
        raw = c.read_file(path, self.f.window)
        self.assertEqual(c.fingerprint(raw)["git_blob"], c.FIXED_SOURCES[str(path.relative_to(c.ROOT))])
        spec = importlib.util.spec_from_file_location(name, path)
        producer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(producer)
        self.assertEqual(c.ORIGINALS, producer.ORIGINALS)
        self.assertEqual((c.MAX_FILE, c.MAX_ORIGINALS, c.CHUNK, c.MAX_FRAME),
                         (producer.MAX_FILE, producer.MAX_TEXT, producer.CHUNK, producer.MAX_FRAME))
        self.assertEqual(len(c.ORIGINALS), 75)
        self.assertEqual(len(c.DIRECTORIES), 19)
        self.assertEqual(c.FIXED_SOURCES[c.HTTP_SOURCE], "3de555288b2b1f4e64d492fc12c8e43b9726035f")

    def test_real_declared_checkout_has_all_seven_original_sources(self):
        execution = c.collection_environment()
        before = c.source_identity(self.f.window, execution)
        self.assertEqual(before, c.source_identity(self.f.window, execution))
        self.assertEqual([row["path"] for row in before["files"]], list(c.SOURCE_PATHS))
        self.assertEqual(len(before["files"]), 7)
        self.assertEqual(before["commit"], os.environ["GITHUB_SHA"])
        for row in before["files"]:
            self.assertEqual(c.fingerprint(c.read_file(c.ROOT / row["path"], self.f.window)),
                             {key: row[key] for key in ("bytes", "sha256", "git_blob")})

    def test_complete_crc_archive_preserves_utf16_bom_binary_empty_and_missing(self):
        source = {
            "before.json": b'\xef\xbb\xbf{"unsafe":9007199254740993}\r\n',
            "lifecycle/install.log": b"\xff\xfe" + "Українська\r\n".encode("utf-16-le"),
            "lifecycle/shortcuts-process.log": b"\x00\xff\xfeopaque\x00",
            "control-before/stderr.log": b"",
        }
        raw = self.f.archive(source, directories=True, compression=zipfile.ZIP_DEFLATED)
        selected, inventory = self.f.read(raw)
        self.assertEqual(selected, source)
        self.assertEqual(len(inventory), 23)
        self.assertTrue(all(row["crc_verified"] for row in inventory))
        manifest = c.build_manifest(selected, inventory, self.f.collector())
        rows = {row["path"]: row for row in manifest["archive_presence_inventory"]}
        self.assertEqual(rows["control-before/stderr.log"]["chunks"], 0)
        self.assertEqual(rows["control-before/stderr.log"]["sha256"], hashlib.sha256(b"").hexdigest())
        self.assertEqual(rows["after.json"], dict(path="after.json", archive_presence="ABSENT"))
        self.assertEqual(manifest["inventory_origin"],
                         "DERIVED_FROM_AUTHENTICATED_ARTIFACT_NOT_ORIGINAL_PRIMARY")
        self.assertEqual(manifest["original_primary_inventory"], "UNAVAILABLE")

    def test_wrong_archive_size_digest_and_actual_member_crc_are_refused(self):
        raw = self.f.archive({"result.json": b"unique-raw-original"})
        pin = self.f.pin(raw)
        for changed in ({**pin, "bytes": len(raw)+1}, {**pin, "sha256": "0"*64}):
            with self.subTest(pin=changed), mock.patch.object(c, "ARTIFACT", changed):
                with self.assertRaisesRegex(ValueError, "fingerprint"):
                    c.read_archive(raw, self.f.window)
        corrupt = raw.replace(b"unique-raw-original", b"unique-raw-originaL", 1)
        with mock.patch.object(c, "ARTIFACT", self.f.pin(corrupt)):
            with self.assertRaises(zipfile.BadZipFile):
                c.read_archive(corrupt, self.f.window)

    def test_undeclared_alias_case_and_traversal_names_are_refused_without_extraction(self):
        invalid = ("unknown.txt", "/result.json", "../result.json", "./result.json", "Result.json",
                   "lifecycle//result.json", "lifecycle\\result.json", "C:result.json")
        for name in invalid:
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, "unsafe"):
                    self.f.read(self.f.archive([(name, b"x")]))
        self.assertEqual(list(self.f.root.iterdir()), [])

    def test_duplicate_file_and_directory_aliases_are_refused(self):
        for entries in ([("result.json", b"a"), ("result.json", b"b")],
                        [("lifecycle/", b""), ("lifecycle/", b"")],
                        [("lifecycle", b"x")]):
            with self.subTest(entries=entries):
                with self.assertRaises(ValueError):
                    self.f.read(self.f.archive(entries))

    def test_symlink_special_encrypted_and_unsupported_compression_are_refused(self):
        for mode in (stat.S_IFLNK, stat.S_IFIFO, stat.S_IFSOCK, stat.S_IFDIR):
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, "w") as target:
                info = zipfile.ZipInfo("result.json")
                info.external_attr = (mode | 0o600) << 16
                target.writestr(info, b"x")
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, "unsafe"):
                self.f.read(stream.getvalue())
        for field, value in ((8, 1), (10, zipfile.ZIP_BZIP2)):
            raw = bytearray(self.f.archive({"result.json": b"x"}))
            at = raw.index(b"PK\x01\x02")
            struct.pack_into("<H", raw, at+field, value)
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "unsafe"):
                self.f.read(bytes(raw))

    def test_central_directory_file_aggregate_and_entry_bounds_precede_expansion(self):
        for count, declared in ((1, c.MAX_FILE+1), (3, 11*1024**2)):
            raw = bytearray(self.f.archive({name: b"x" for name in c.ORIGINALS[:count]}))
            at = 0
            for _ in range(count):
                at = raw.index(b"PK\x01\x02", at)
                struct.pack_into("<I", raw, at+24, declared)
                at += 46
            with self.subTest(count=count), self.assertRaises(ValueError):
                self.f.read(bytes(raw))
        too_many = [("result.json", b"")] * (c.MAX_ENTRIES+1)
        with self.assertRaisesRegex(ValueError, "entry"):
            self.f.read(self.f.archive(too_many))

    def test_nested_member_and_archive_closes_keep_original_error_and_window(self):
        first = OSError("authentic finite read failure")
        events = []
        class Resource:
            def __init__(self, name): self.name = name
            def close(self):
                events.append(self.name)
                raise RuntimeError(self.name)
        window = FiniteWindow(lambda _: events.append("clock"))
        with self.assertRaises(OSError) as caught:
            with c.owned(Resource("archive"), window):
                with c.owned(Resource("member"), window):
                    raise first
        self.assertIs(caught.exception, first)
        self.assertEqual(events, ["member", "clock", "archive", "clock"])
        hostile = OSError("first")
        hostile.add_note = lambda _: (_ for _ in ()).throw(RuntimeError("notes"))
        self.assertIs(c.keep(hostile, RuntimeError("close"), "close"), hostile)

    def test_actual_member_close_failure_does_not_produce_a_manifest(self):
        raw = self.f.archive({"result.json": b"finite"})
        original = zipfile.ZipExtFile.close
        calls = []
        def fail_close(stream):
            if not stream.closed:
                calls.append(True)
                original(stream)
                raise OSError("finite member close")
            return original(stream)
        with mock.patch.object(c, "ARTIFACT", self.f.pin(raw)), \
                mock.patch.object(zipfile.ZipExtFile, "close", fail_close):
            with self.assertRaisesRegex(OSError, "finite member close"):
                c.read_archive(raw, self.f.window)
        self.assertEqual(calls, [True])

    def test_shards_join_every_byte_once_in_declared_order_across_empty_files(self):
        selected = {
            c.ORIGINALS[0]: b"A"*(c.CHUNK*128-3),
            c.ORIGINALS[1]: b"",
            c.ORIGINALS[2]: b"\xff\xfe\x00"*5000,
            "result.json": b"\xef\xbb\xbf{\r\n}",
        }
        manifest = self.f.manifest(selected)
        seen, reconstructed = [], {name: bytearray() for name in selected}
        for shard in range(manifest["shards"]):
            stream = io.StringIO()
            result = c.emit_shard(manifest, selected, shard, c.Emitter(self.f.window, stream))
            self.assertGreater(result["raw_bytes"], 0)
            self.assertLessEqual(result["raw_bytes"], c.CHUNK*c.SHARD_CHUNKS)
            self.assertLess(len(stream.getvalue().encode("ascii")), c.MAX_PRIMARY)
            for kind, frame in self.f.frames(stream.getvalue()):
                if kind == c.PREFIXES[1]:
                    seen.append(frame["global_chunk"])
                    reconstructed[frame["path"]].extend(base64.b64decode(frame["base64"], validate=True))
        self.assertEqual(seen, list(range(manifest["chunks"])))
        self.assertEqual({name: bytes(raw) for name, raw in reconstructed.items()}, selected)

    def test_all_empty_originals_are_declared_without_any_empty_shard_job(self):
        selected = {name: b"" for name in c.ORIGINALS}
        raw = self.f.archive(selected, directories=True)
        recovered, inventory = self.f.read(raw)
        self.assertEqual(recovered, selected)
        self.assertEqual(len(inventory), 94)
        manifest = c.build_manifest(recovered, inventory, self.f.collector())
        self.assertEqual((manifest["chunks"], manifest["shards"], manifest["present"]), (0, 0, 75))
        for row in manifest["archive_presence_inventory"]:
            self.assertEqual(row["archive_presence"], "PRESENT")
            self.assertEqual(row["chunks"], 0)
            self.assertEqual(row["git_blob"], c.fingerprint(b"")["git_blob"])
        with self.assertRaisesRegex(ValueError, "nonempty"):
            c.emit_shard(manifest, selected, 0, c.Emitter(self.f.window, io.StringIO()))

    def test_derived44_shard_ceiling_covers_real75_file_rounding_without_large_allocation(self):
        sizes = [c.MAX_FILE, c.MAX_FILE-73] + [1]*73
        self.assertEqual(len(sizes), 75)
        self.assertEqual(sum(sizes), c.MAX_ORIGINALS)
        chunks = sum((size+c.CHUNK-1)//c.CHUNK for size in sizes)
        self.assertEqual(chunks, 5535)
        self.assertEqual((chunks+c.SHARD_CHUNKS-1)//c.SHARD_CHUNKS, 44)
        self.assertEqual(c.MAX_GLOBAL_CHUNKS, 5536)
        self.assertLessEqual(chunks, c.MAX_GLOBAL_CHUNKS)

    def test_changed_original_missing_empty_or_out_of_range_shard_is_refused(self):
        selected = {"result.json": b"same", "before.json": b""}
        manifest = self.f.manifest(selected)
        for changed in ({**selected, "result.json": b"diff"},
                        {"result.json": b"same"}):
            with self.subTest(changed=changed), self.assertRaises((ValueError, KeyError)):
                c.emit_shard(manifest, changed, 0, c.Emitter(self.f.window, io.StringIO()))
        for index in (-1, manifest["shards"], True):
            with self.subTest(index=index), self.assertRaises(ValueError):
                c.emit_shard(manifest, selected, index, c.Emitter(self.f.window, io.StringIO()))

    def test_metadata_raw_bom_unsafe_integer_and_partial_status_are_not_normalized(self):
        raw = b'\xef\xbb\xbf{\r\n"unsafe":9007199254740993}\r\n'
        stream = io.StringIO()
        emitter = c.Emitter(self.f.window, stream)
        emitter.metadata("api-before/run.json", raw)
        emitter.metadata("api-after/run.json", raw[:-1], complete=False)
        rows = self.f.frames(stream.getvalue())
        self.assertEqual(base64.b64decode(rows[0][1]["base64"], validate=True), raw)
        self.assertEqual(rows[0][1]["git_blob"], c.fingerprint(raw)["git_blob"])
        self.assertEqual(rows[1][1]["status"], "PARTIAL_UNADMITTED")
        self.assertEqual(c.decode(raw)["unsafe"], 9007199254740993)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            c.decode(b'{"id":1,"id":1}')
        with self.assertRaises(ValueError):
            c.decode(b'{"value":NaN}')

    def test_frame_total_short_write_flush_and_original_deadline_are_fail_closed(self):
        emitter = c.Emitter(self.f.window, io.StringIO())
        with self.assertRaisesRegex(ValueError, "bound"):
            emitter.frame(c.PREFIXES[3], {"oversize": "x"*c.MAX_FRAME})
        emitter.bytes = c.MAX_PRIMARY-1
        with self.assertRaisesRegex(ValueError, "bound"):
            emitter.frame(c.PREFIXES[3], {"status": "x"})
        class Short(io.StringIO):
            def write(self, text): return max(0, len(text)-1)
        with self.assertRaisesRegex(ValueError, "short"):
            c.Emitter(self.f.window, Short()).frame(c.PREFIXES[3], {})
        class Flush(io.StringIO):
            def flush(self): raise OSError("flush")
        with self.assertRaisesRegex(OSError, "flush"):
            c.Emitter(self.f.window, Flush()).frame(c.PREFIXES[3], {})
        window = FiniteWindow(lambda count: (_ for _ in ()).throw(TimeoutError("after flush")) if count == 2 else None)
        stream = io.StringIO()
        with self.assertRaisesRegex(TimeoutError, "after flush"):
            c.Emitter(window, stream).frame(c.PREFIXES[3], {"finite": True})
        self.assertIn("finite", stream.getvalue())

    def test_actual_http_response_read1_uses_owned_socket_and_preserves_bounded_bytes(self):
        body = b"\xef\xbb\xbfraw\r\n\x00\xff"
        response, sock = self.f.response(body)
        partial = bytearray()
        with c.owned(response, self.f.window):
            self.assertEqual(c.response_body(response, len(body), self.f.window, partial), body)
        self.assertEqual(bytes(partial), body)
        self.assertTrue(sock.timeouts)
        self.assertTrue(all(0 < value <= 15 for value in sock.timeouts))
        self.assertTrue(sock.stream.closed)

    def test_http_header_and_body_framing_refusals_precede_any_response_read1(self):
        headers_cases = [
            [("Transfer-Encoding", "chunked")],
            [("Content-Encoding", "gzip"), ("Content-Length", "1")],
            [("Content-Length", "1"), ("Content-Length", "1")],
            [("Content-Length", "2")],
        ]
        for headers in headers_cases:
            response, sock = self.f.response(b"x", headers=headers)
            with self.subTest(headers=headers), c.owned(response, self.f.window), \
                    mock.patch.object(response, "read1", wraps=response.read1) as read1:
                with self.assertRaises(ValueError):
                    c.response_body(response, 1, self.f.window, bytearray())
                read1.assert_not_called()
            self.assertTrue(sock.stream.closed)

    def test_http_ordinary_eof_truncation_and_oversize_remain_distinct(self):
        response, _ = self.f.response(b"no-length", headers=[])
        with c.owned(response, self.f.window):
            self.assertEqual(c.response_body(response, 9, self.f.window, bytearray()), b"no-length")
        response, _ = self.f.response(b"short", headers=[("Content-Length", "6")])
        partial = bytearray()
        with c.owned(response, self.f.window), self.assertRaisesRegex(ValueError, "declared"):
            c.response_body(response, 6, self.f.window, partial)
        self.assertEqual(partial, b"short")
        response, _ = self.f.response(b"12345", headers=[])
        partial = bytearray()
        with c.owned(response, self.f.window), self.assertRaisesRegex(ValueError, "bound"):
            c.response_body(response, 4, self.f.window, partial)
        self.assertEqual(partial, b"12345")

    def test_late_returned_http_bytes_survive_first_error_and_actual_response_close(self):
        response, sock = self.f.response(b"returned-first")
        partial = bytearray()
        first = TimeoutError("original deadline")
        def late(_):
            if partial:
                raise first
        window = FiniteWindow(late)
        with self.assertRaises(TimeoutError) as caught:
            with c.owned(response, window):
                c.response_body(response, 32, window, partial)
        self.assertIs(caught.exception, first)
        self.assertEqual(bytes(partial), b"returned-first")
        self.assertTrue(sock.stream.closed)

    def test_authenticated_redirect_closes_before_token_free_fixed_storage_request(self):
        location = "https://finite.blob.core.windows.net/artifact?sig=finite"
        redirect, first_sock = self.f.response(b"not-drained", status=302, headers=[("Location", location)])
        final, final_sock = self.f.response(b"zip")
        calls = []
        class Opener:
            def open(inner, request, timeout):
                calls.append((request.full_url, dict(request.header_items()), timeout,
                              request._resonance_download_deadline))
                if len(calls) == 1:
                    return redirect
                self.assertTrue(first_sock.stream.closed)
                return final
        with mock.patch.dict(os.environ, {"GH_READ_TOKEN": "finite-token"}), \
                mock.patch.object(redirect, "read1", wraps=redirect.read1) as body_read:
            result = c.api_get("zip", 3, Opener(), self.f.window, bytearray())
        self.assertEqual(result, b"zip")
        self.assertEqual(calls[0][1].get("Authorization"), "Bearer finite-token")
        self.assertNotIn("Authorization", calls[1][1])
        self.assertEqual(calls[1][0], location)
        self.assertEqual(calls[0][3], calls[1][3])
        body_read.assert_not_called()
        self.assertTrue(final_sock.stream.closed)

    def test_foreign_or_ambiguous_redirects_and_second_redirect_are_closed_and_refused(self):
        locations = ("http://finite.blob.core.windows.net/a", "https://evil.example/a",
                     "https://user:password@finite.blob.core.windows.net/a",
                     "https://finite.blob.core.windows.net:444/a",
                     "https://finite.blob.core.windows.net/a#fragment")
        for location in locations:
            response, sock = self.f.response(b"", status=302, headers=[("Location", location)])
            opener = mock.Mock()
            opener.open.return_value = response
            with self.subTest(location=location), mock.patch.dict(os.environ, {"GH_READ_TOKEN": "finite"}):
                with self.assertRaises(ValueError):
                    c.api_get("zip", 10, opener, self.f.window, bytearray())
            self.assertTrue(sock.stream.closed)
            self.assertEqual(opener.open.call_count, 1)
        a, sa = self.f.response(b"", status=302, headers=[("Location", "https://finite.actions.githubusercontent.com/a")])
        b, sb = self.f.response(b"", status=302, headers=[("Location", "https://other.blob.core.windows.net/a")])
        opener = mock.Mock()
        opener.open.side_effect = [a, b]
        with mock.patch.dict(os.environ, {"GH_READ_TOKEN": "finite"}), self.assertRaisesRegex(ValueError, "successful"):
            c.api_get("zip", 10, opener, self.f.window, bytearray())
        self.assertTrue(sa.stream.closed and sb.stream.closed)
        self.assertEqual(opener.open.call_count, 2)

    def test_http_error_and_redirect_close_failure_keep_the_authentic_first_owner(self):
        response, sock = self.f.response(b"error", status=403)
        first = urllib.error.HTTPError("https://api.github.com/fixed", 403, "finite", response.headers, response)
        opener = mock.Mock()
        opener.open.side_effect = first
        with mock.patch.dict(os.environ, {"GH_READ_TOKEN": "finite"}), self.assertRaises(urllib.error.HTTPError) as caught:
            c.api_get("run", 100, opener, self.f.window, bytearray())
        self.assertIs(caught.exception, first)
        self.assertTrue(sock.stream.closed)
        response, sock = self.f.response(b"", status=302,
            headers=[("Location", "https://finite.blob.core.windows.net/a")])
        close = response.close
        error = OSError("authentic redirect close")
        def fail_close():
            close()
            raise error
        response.close = fail_close
        opener = mock.Mock()
        opener.open.return_value = response
        with mock.patch.dict(os.environ, {"GH_READ_TOKEN": "finite"}), self.assertRaises(OSError) as caught:
            c.api_get("zip", 10, opener, self.f.window, bytearray())
        self.assertIs(caught.exception, error)
        self.assertEqual(opener.open.call_count, 1)
        response.close = close

    def test_actual_run_attempt_job_and_artifact_identity_mismatches_are_refused(self):
        values = self.f.binding()
        c.validate_binding(*values)
        changes = [
            (0, ("run_attempt",), 2), (0, ("head_sha",), "0"*40),
            (0, ("path",), "other.yml"), (0, ("conclusion",), "failure"),
            (0, ("repository", "full_name"), "other/repository"),
            (1, ("total_count",), 2), (1, ("jobs", 0, "id"), 1),
            (1, ("jobs", 0, "head_sha"), "0"*40),
            (2, ("size_in_bytes",), c.ARTIFACT["bytes"]+1),
            (2, ("digest",), "sha256:"+"0"*64), (2, ("expired",), True),
            (2, ("workflow_run", "id"), 1),
        ]
        for row, keys, replacement in changes:
            changed = copy.deepcopy(values)
            cursor = changed[row]
            for key in keys[:-1]:
                cursor = cursor[key]
            cursor[keys[-1]] = replacement
            with self.subTest(keys=keys), self.assertRaises(ValueError):
                c.validate_binding(*changed)

    def test_raw_api_frames_precede_parse_and_partial_failure_keeps_original_error(self):
        valid = self.f.binding()
        raws = [c.encoded(value) for value in valid]
        malformed = b'{"id":'
        stream = io.StringIO()
        with mock.patch.object(c, "api_get", side_effect=[malformed, *raws[1:]]), self.assertRaises(ValueError):
            c.api_snapshot("before", self.f.opener, self.f.window, c.Emitter(self.f.window, stream))
        rows = self.f.frames(stream.getvalue())
        self.assertEqual(len(rows), 3)
        self.assertEqual(base64.b64decode(rows[0][1]["base64"], validate=True), malformed)
        first = OSError("actual finite read failure")
        def fail(role, maximum, opener, window, partial):
            partial.extend(b'{"incomplete":')
            raise first
        stream = io.StringIO()
        with mock.patch.object(c, "api_get", side_effect=fail), self.assertRaises(OSError) as caught:
            c.api_snapshot("after", self.f.opener, self.f.window, c.Emitter(self.f.window, stream))
        self.assertIs(caught.exception, first)
        row = self.f.frames(stream.getvalue())[0][1]
        self.assertEqual(row["status"], "PARTIAL_UNADMITTED")
        self.assertEqual(base64.b64decode(row["base64"], validate=True), b'{"incomplete":')

    def test_genuine_plan_output_is_read_back_and_indirect_or_outside_paths_refused(self):
        temp = self.f.root / "runner"; temp.mkdir()
        output = temp / "out"; output.write_bytes(b"prior=original\n")
        with mock.patch.dict(os.environ, {"RUNNER_TEMP": str(temp), "GITHUB_OUTPUT": str(output)}):
            c.write_plan(2, "a"*64, self.f.window)
        self.assertEqual(output.read_bytes(), b"prior=original\nshards=[0,1]\nmanifest_sha256="
                         + b"a"*64 + b"\nhas_shards=true\n")
        outside = self.f.root / "outside"; outside.write_bytes(b"")
        with mock.patch.dict(os.environ, {"RUNNER_TEMP": str(temp), "GITHUB_OUTPUT": str(outside)}):
            with self.assertRaisesRegex(ValueError, "outside"):
                c.write_plan(1, "a"*64, self.f.window)
        linked = temp / "link"; linked.symlink_to(output)
        with mock.patch.dict(os.environ, {"RUNNER_TEMP": str(temp), "GITHUB_OUTPUT": str(linked)}):
            with self.assertRaises(ValueError):
                c.write_plan(1, "a"*64, self.f.window)

    def test_real_source_close_mutation_and_first_error_remain_observable(self):
        path = self.f.root / "ordinary.py"
        path.write_bytes(b"before")
        original = Path.open
        class Mutating:
            def __init__(self, stream): self.stream = stream
            def __getattr__(self, name): return getattr(self.stream, name)
            def close(self):
                self.stream.close()
                with original(path, "wb") as writer:
                    writer.write(b"change")
        def opening(value, *args, **kwargs):
            stream = original(value, *args, **kwargs)
            return Mutating(stream) if value == path and args == ("rb",) else stream
        with mock.patch.object(Path, "open", opening), self.assertRaisesRegex(ValueError, "after close"):
            c.read_file(path, self.f.window)
        self.assertEqual(path.read_bytes(), b"change")

    def test_inspect_and_shard_use_real_closure_but_finite_transport_and_same_manifest(self):
        # Only the network seam and artifact bytes are finite; actual committed
        # source reads, helper module lifetime, ZIP CRC, plan file and frames run.
        selected = {c.ORIGINALS[0]: b"x"*(c.CHUNK+3), "result.json": b"\xff\xfeopaque\x00",
                    c.ORIGINALS[1]: b""}
        raw = self.f.archive(selected)
        pin = self.f.pin(raw)
        temp = self.f.root / "runner"; temp.mkdir()
        output = temp / "out"; output.write_bytes(b"")
        def transport(role, maximum, opener, window, partial):
            data = raw if role == "zip" else c.encoded(dict(zip(("run","jobs","artifact"), self.f.binding()))[role])
            self.assertLessEqual(len(data), maximum)
            partial.extend(data)
            return data
        with mock.patch.object(c, "ARTIFACT", pin), mock.patch.object(c, "api_get", side_effect=transport), \
                mock.patch.dict(os.environ, {"RUNNER_TEMP": str(temp), "GITHUB_OUTPUT": str(output)}):
            # Fixture owns one helper module. Close it before collect owns that exact role.
            self.f.http_stack.close()
            inspect = io.StringIO()
            self.assertEqual(c.collect("inspect", None, None, self.f.window,
                                       c.Emitter(self.f.window, inspect)), 0)
            inspect_rows = self.f.frames(inspect.getvalue())
            end = inspect_rows[-1][1]
            manifest_sha = end["manifest"]["sha256"]
            self.assertEqual(end["status"], "COLLECTED_ARTIFACT_INVENTORY")
            self.assertIn(b"shards=[0]\n", output.read_bytes())
            shard = io.StringIO()
            self.assertEqual(c.collect("shard", 0, manifest_sha, self.f.window,
                                       c.Emitter(self.f.window, shard)), 0)
            rows = self.f.frames(shard.getvalue())
            self.assertEqual(rows[-1][1]["native_acceptance"], "NOT_READMITTED_BY_COLLECTOR")
            self.assertEqual(rows[-1][1]["manifest"], end["manifest"])
            names = {value["path"] for kind, value in rows if kind == c.PREFIXES[0]}
            self.assertEqual(names, set(c.META_PATHS) | {"manifest.json"})
            reconstructed = {name: bytearray() for name in selected}
            for kind, value in rows:
                if kind == c.PREFIXES[1]:
                    reconstructed[value["path"]].extend(base64.b64decode(value["base64"], validate=True))
            self.assertEqual({name: bytes(body) for name, body in reconstructed.items()}, selected)
            with self.assertRaisesRegex(ValueError, "inspect manifest"):
                c.collect("shard", 0, "0"*64, self.f.window, c.Emitter(self.f.window, io.StringIO()))

    def test_source_or_metadata_failure_never_writes_plan_or_success_terminal(self):
        first = OSError("finite ownership failure")
        stream = io.StringIO()
        with mock.patch.object(c, "collection_environment", return_value={}), \
                mock.patch.object(c, "source_identity", side_effect=first), \
                mock.patch.object(c, "write_plan") as plan, \
                mock.patch.object(sys, "stdout", stream):
            self.assertEqual(c.main(["--phase", "inspect"]), 1)
        plan.assert_not_called()
        rows = self.f.frames(stream.getvalue())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1]["status"], "FAIL_INCOMPLETE_RECOVERY")
        self.assertEqual(rows[0][1]["error_type"], "OSError")
        self.assertNotIn("COLLECTED_ARTIFACT", stream.getvalue())


def main():
    global RUN_WINDOW
    if "GH_READ_TOKEN" in os.environ:
        raise SystemExit("Whole offline contracts must run before the acquisition token is exposed.")
    RUN_WINDOW = c.Window()
    def audit(event, arguments):
        if event in ("socket.connect", "socket.getaddrinfo", "os.startfile", "os.startfile/2"):
            raise RuntimeError("Network and native execution are outside these finite contracts.")
    sys.addaudithook(audit)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(CoreOriginalContracts)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    RUN_WINDOW.check()
    if result.testsRun != 29 or not result.wasSuccessful() or result.skipped:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
