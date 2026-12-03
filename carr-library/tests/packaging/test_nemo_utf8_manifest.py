"""Portable PE/resource contracts; fixture executables are never executed."""
from __future__ import annotations

import base64
import ctypes
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

PATH = Path(__file__).resolve().parents[2] / "scripts/nemo_utf8_manifest.py"
SPEC = importlib.util.spec_from_file_location("nemo_utf8_manifest_contract", PATH)
utility = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(utility)

MANIFEST = (
    b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
    b'<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">'
    b'<!--retain the original declaration-->'
    b'<trustInfo xmlns="urn:schemas-microsoft-com:asm.v3"><security>'
    b'<requestedPrivileges><requestedExecutionLevel level="asInvoker" uiAccess="false"/>'
    b'</requestedPrivileges></security></trustInfo></assembly>'
)


def resources_bytes(resources):
    data = bytearray()
    nested = {}
    for (kind, name, language), value in resources.items():
        nested.setdefault(kind, {}).setdefault(name, {})[language] = value

    def directory(items, depth):
        data.extend(b"\0" * (-len(data) % 4))
        offset = len(data)
        data.extend(b"\0" * (16 + 8 * len(items)))
        struct.pack_into("<HH", data, offset + 12, 0, len(items))
        for index, (name, item) in enumerate(sorted(items.items())):
            if depth < 2:
                child = directory(item, depth + 1) | 0x80000000
            else:
                codepage, raw = item
                data.extend(b"\0" * (-len(data) % 4))
                child = len(data)
                data.extend(b"\0" * 16)
                data.extend(b"\0" * (-len(data) % 4))
                payload = len(data)
                data.extend(raw)
                struct.pack_into("<IIII", data, child, 0x3000 + payload, len(raw), codepage, 0)
            struct.pack_into("<II", data, offset + 16 + 8 * index, name, child)
        return offset

    assert directory(nested, 0) == 0
    return bytes(data)


def image(resources=None):
    """A synthetic three-section PE byte fixture, not an engine or native test."""
    if resources is None:
        resources = {(16, 1, 1033): (0, b"original version bytes"),
                     (24, 1, 1033): (0, MANIFEST)}
    resource = resources_bytes(resources)
    resource_padded = resource + b"\0" * (-len(resource) % 512)
    header = bytearray(512)
    header[:2] = b"MZ"
    struct.pack_into("<I", header, 0x3C, 0x80)
    header[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", header, 0x84, 0x8664, 3, 123456, 0, 0, 240, 0x22)
    optional = 0x98
    struct.pack_into("<H", header, optional, 0x20B)
    struct.pack_into("<I", header, optional + 8, 512 + len(resource_padded))
    struct.pack_into("<I", header, optional + 16, 0x1000)
    struct.pack_into("<Q", header, optional + 24, 0x140000000)
    struct.pack_into("<II", header, optional + 32, 4096, 512)
    struct.pack_into("<II", header, optional + 56,
                     0x3000 + ((len(resource) + 4095) // 4096) * 4096, 512)
    struct.pack_into("<HH", header, optional + 68, 3, 0x8160)
    struct.pack_into("<I", header, optional + 108, 16)
    struct.pack_into("<II", header, optional + 112 + 8, 0x2000, 20)
    struct.pack_into("<II", header, optional + 112 + 16, 0x3000, len(resource))
    sections = [
        (b".text", 32, 0x1000, 512, 0x200, 0x60000020),
        (b".rdata", 32, 0x2000, 512, 0x400, 0x40000040),
        (b".rsrc", len(resource), 0x3000, len(resource_padded), 0x600, 0x40000040),
    ]
    for index, (name, virtual, rva, size, offset, flags) in enumerate(sections):
        position = optional + 240 + index * 40
        header[position:position + 8] = name.ljust(8, b"\0")
        struct.pack_into("<IIIIIIHHI", header, position + 8, virtual, rva, size,
                         offset, 0, 0, 0, 0, flags)
    return bytes(header) + b"\xC3" + b"\0" * 511 + b"import descriptor".ljust(512, b"\0") + resource_padded


def changed(raw, offset, value):
    result = bytearray(raw)
    result[offset:offset + len(value)] = value
    return bytes(result)


class ManifestCopyContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve(strict=True)
        self.source = self.root / "original.exe"
        self.target = self.root / "derived.exe"
        self.raw = image()
        self.source.write_bytes(self.raw)
        self.pin = hashlib.sha256(self.raw).hexdigest()

    def prepare(self):
        return utility.prepare_utf8_copy(
            self.source, self.target, expected_sha256=self.pin, expected_bytes=len(self.raw))

    @staticmethod
    def write_fixture_manifest(path, language, raw):
        parsed = utility._pe(path.read_bytes())
        resources = dict(parsed["resources"])
        key = parsed["manifest_key"]
        assert key == (24, 1, language)
        resources[key] = (1252, raw)
        path.write_bytes(image(resources))
        return (1252, 1252)

    def test_bounded_pe_inventory_observes_real_byte_ranges_and_language(self):
        parsed = utility._pe(self.raw)
        self.assertEqual(parsed["manifest_key"], (24, 1, 1033))
        self.assertEqual(parsed["resources"][(16, 1, 1033)][1], b"original version bytes")
        self.assertEqual(parsed["entry_point"], 0x1000)
        self.assertEqual(parsed["imports"][0]["sha256"],
                         hashlib.sha256(b"import descriptor".ljust(20, b"\0")).hexdigest())
        self.assertEqual(parsed["security_directory"], (0, 0))

    def test_malformed_or_embedded_signed_pe_is_refused(self):
        inputs = [
            b"not a PE", self.raw[:100],
            changed(self.raw, 0x98 + 112 + 4 * 8, struct.pack("<II", 1234, 32)),
            changed(self.raw, 0x98 + 112 + 4 * 8, struct.pack("<II", 0, 32)),
            changed(self.raw, 0x98 + 108, struct.pack("<I", 17)),
            changed(self.raw, 0x84, struct.pack("<H", 0xAA64)),
            changed(self.raw, 0x98 + 240 + 40 + 20, struct.pack("<I", 0x200)),
            changed(self.raw, 0x98 + 112 + 16, struct.pack("<II", 0x3000, 2**31)),
        ]
        for raw in inputs:
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                utility._pe(raw)

    def test_manifest_preserves_trust_settings_comments_and_existing_windows_settings(self):
        for original in (MANIFEST, MANIFEST.replace(
                b"</assembly>", b'<application xmlns="urn:schemas-microsoft-com:asm.v3">'
                b'<windowsSettings><longPathAware xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">'
                b'true</longPathAware></windowsSettings></application></assembly>')):
            with self.subTest(original=hashlib.sha256(original).hexdigest()):
                derived = utility._manifest(original)
                self.assertIn(b"retain the original declaration", derived)
                root = ET.fromstring(derived)
                execution = root.find(".//{" + utility.ASM3 + "}requestedExecutionLevel")
                self.assertEqual(execution.attrib, {"level": "asInvoker", "uiAccess": "false"})
                codepages = root.findall(".//{" + utility.SETTINGS2019 + "}activeCodePage")
                self.assertEqual([node.text for node in codepages], ["UTF-8"])
                if b"longPathAware" in original:
                    self.assertIn(b"longPathAware", derived)
                    self.assertIn(b">true<", derived)

    def test_manifest_rejects_existing_policy_dtd_ambiguity_and_bounds(self):
        extra = b'<application xmlns="urn:schemas-microsoft-com:asm.v3"/>'
        inputs = [
            b" " * (utility.MAX_MANIFEST_BYTES + 1),
            b'<!DOCTYPE assembly [<!ENTITY x "x">]>' + MANIFEST,
            MANIFEST.replace(b"</assembly>", b"<activeCodePage>UTF-8</activeCodePage></assembly>"),
            MANIFEST.replace(b"</assembly>", extra + extra + b"</assembly>"),
            MANIFEST.replace(b'manifestVersion="1.0"', b'manifestVersion="2.0"'),
        ]
        for raw in inputs:
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                utility._manifest(raw)

    def test_exact_manifest_is_the_only_resource_change_admitted(self):
        original = utility._pe(self.raw)
        expected = utility._manifest(MANIFEST)
        resources = dict(original["resources"])
        resources[(24, 1, 1033)] = (0, expected)
        valid = image(resources)
        with mock.patch("builtins.print") as output:
            utility._verify(original, utility._pe(valid), expected, expected_codepage=0)
        output.assert_not_called()
        for damage in ("version", "version-codepage", "manifest", "language", "codepage"):
            changed_resources = dict(resources)
            if damage == "version":
                changed_resources[(16, 1, 1033)] = (0, b"changed version")
            elif damage == "version-codepage":
                changed_resources[(16, 1, 1033)] = (1252, b"original version bytes")
            elif damage == "manifest":
                changed_resources[(24, 1, 1033)] = (0, expected + b" ")
            elif damage == "language":
                changed_resources[(24, 1, 0)] = changed_resources.pop((24, 1, 1033))
            else:
                changed_resources[(24, 1, 1033)] = (65001, expected)
            with self.subTest(damage=damage), mock.patch("sys.stdout", new_callable=io.StringIO) as output:
                with self.assertRaises(ValueError):
                    utility._verify(original, utility._pe(image(changed_resources)), expected, expected_codepage=0)
                lines = output.getvalue().splitlines()
                if damage not in ("manifest", "codepage"):
                    self.assertEqual(lines, [])
                    continue
                self.assertTrue(all(len((line + "\n").encode("utf-8")) <= 16 * 1024 for line in lines))
                frames = [(line.split(" ", 1)[0], json.loads(line.split(" ", 1)[1])) for line in lines]
                self.assertEqual(frames[0][0], "NEMO_MANIFEST_VERIFY_FAILURE")
                observation = frames[0][1]
                self.assertEqual(observation["status"], "FAIL")
                self.assertEqual(observation["failed_copy"], "UNACCEPTED")
                self.assertEqual(observation["resource"], dict(type=24, name=1, language=1033))
                self.assertEqual(observation["comparisons"],
                    dict(codepage_equal=damage != "codepage", manifest_bytes_equal=damage != "manifest"))
                actual = changed_resources[(24, 1, 1033)]
                for role, codepage, raw in (("original", 0, MANIFEST),
                                           ("planned", 0, expected),
                                           ("derived", actual[0], actual[1])):
                    item = next(row for row in observation["manifests"] if row["role"] == role)
                    self.assertEqual(item, dict(role=role, codepage=codepage,
                        bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest()))
                    chunks = [row for kind, row in frames[1:] if row["role"] == role]
                    self.assertTrue(chunks)
                    self.assertEqual([row["index"] for row in chunks], list(range(len(chunks))))
                    self.assertTrue(all(row["chunks"] == len(chunks) for row in chunks))
                    decoded = [base64.b64decode(row["base64"], validate=True) for row in chunks]
                    for row, chunk in zip(chunks, decoded):
                        self.assertEqual(row["bytes"], len(chunk))
                        self.assertEqual(row["sha256"], hashlib.sha256(chunk).hexdigest())
                    self.assertEqual(b"".join(decoded), raw)
        # A measured native writer can change only this selected resource's
        # metadata. It is an exact single value, never a permissive allowlist.
        for native_codepage in (1252, 65001):
            native_resources = dict(resources)
            native_resources[(24, 1, 1033)] = (native_codepage, expected)
            with self.subTest(native_codepage=native_codepage), mock.patch("builtins.print") as output:
                utility._verify(original, utility._pe(image(native_resources)), expected,
                                expected_codepage=native_codepage)
                output.assert_not_called()
                for wrong in (0, 1251, 932):
                    foreign = dict(native_resources)
                    foreign[(24, 1, 1033)] = (wrong, expected)
                    with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                        utility._verify(original, utility._pe(image(foreign)), expected,
                                        expected_codepage=native_codepage)
                foreign = dict(native_resources)
                foreign[(16, 1, 1033)] = (native_codepage, b"original version bytes")
                with self.assertRaisesRegex(ValueError, "another resource"):
                    utility._verify(original, utility._pe(image(foreign)), expected,
                                    expected_codepage=native_codepage)
        # Observe the actual largest admitted manifest without a giant log frame.
        maximum = b" " * utility.MAX_MANIFEST_BYTES
        large = dict(original["resources"])
        large[(24, 1, 1033)] = (0, maximum)
        with mock.patch("sys.stdout", new_callable=io.StringIO) as output, self.assertRaises(ValueError):
            utility._verify(original, utility._pe(image(large)), expected, expected_codepage=0)
        frames = [line.split(" ", 1) for line in output.getvalue().splitlines()]
        self.assertTrue(all(len((" ".join(frame) + "\n").encode("utf-8")) <= 16 * 1024
                            for frame in frames))
        parts = [json.loads(raw) for kind, raw in frames
                 if kind == "NEMO_MANIFEST_VERIFY_BYTES" and json.loads(raw)["role"] == "derived"]
        self.assertEqual(len(parts), 11)
        self.assertEqual(b"".join(base64.b64decode(row["base64"]) for row in parts), maximum)
        # Diagnostic output failures and cancellation never replace the first refusal.
        bad = dict(resources)
        bad[(24, 1, 1033)] = (65001, expected)
        for secondary in (OSError("diagnostic write failed"), KeyboardInterrupt("diagnostic interrupted")):
            with self.subTest(error=type(secondary).__name__), mock.patch(
                    "builtins.print", side_effect=secondary), self.assertRaisesRegex(
                    ValueError, "derived manifest is not the exact planned byte sequence") as refused:
                utility._verify(original, utility._pe(image(bad)), expected, expected_codepage=0)
            self.assertTrue(any(str(secondary) in note for note in getattr(refused.exception, "__notes__", ())))

    def test_machine_code_imports_entry_point_and_other_header_changes_are_refused(self):
        original = utility._pe(self.raw)
        resources = dict(original["resources"])
        expected = utility._manifest(MANIFEST)
        resources[(24, 1, 1033)] = (0, expected)
        raw = image(resources)
        mutations = [
            changed(raw, 0x200, b"\x90"),
            changed(raw, 0x400, b"changed"),
            changed(raw, 0x98 + 16, struct.pack("<I", 0x1001)),
            changed(raw, 0x98 + 112 + 8, struct.pack("<II", 0x2001, 20)),
            changed(raw, 0x84 + 4, struct.pack("<I", 999999)),
        ]
        for candidate in mutations:
            with self.subTest(sha=hashlib.sha256(candidate).hexdigest()), self.assertRaises(ValueError):
                utility._verify(original, utility._pe(candidate), expected, expected_codepage=0)

    def test_complete_copy_uses_actual_source_and_returns_only_a_derivation_receipt(self):
        with mock.patch.object(utility, "_native_update", side_effect=self.write_fixture_manifest):
            report = self.prepare()
        self.assertEqual(self.source.read_bytes(), self.raw)
        self.assertNotEqual(self.target.read_bytes(), self.raw)
        self.assertEqual(report["status"], "DERIVED_ONLY")
        self.assertEqual(report["source"]["sha256"], self.pin)
        self.assertEqual(report["target"]["sha256"], hashlib.sha256(self.target.read_bytes()).hexdigest())
        self.assertEqual(report["manifest"]["derived_sha256"],
                         hashlib.sha256(report["manifest"]["derived_utf8"].encode("utf-8")).hexdigest())
        self.assertEqual(report["original_pe"]["non_resource_sections"],
                         report["derived_pe"]["non_resource_sections"])
        self.assertEqual(report["manifest"]["codepage"],
                         dict(original=0, native_before=1252, native_after=1252, derived=1252))
        self.assertEqual(report["native_execution"], "NOT_RUN")
        self.assertIn("EXTERNAL_CATALOG_NOT_INSPECTED", report["signature_scope"])

    def test_existing_target_is_never_replaced_or_sent_to_native_update(self):
        self.target.write_bytes(b"retain existing target")
        with mock.patch.object(utility, "_native_update") as update:
            with self.assertRaises(FileExistsError):
                self.prepare()
        update.assert_not_called()
        self.assertEqual(self.target.read_bytes(), b"retain existing target")
        self.assertEqual(self.source.read_bytes(), self.raw)

    def test_wrong_source_hash_or_size_stops_before_copy_and_native_update(self):
        for size, digest in ((len(self.raw), "0" * 64), (len(self.raw) + 1, self.pin),
                             (True, self.pin), (len(self.raw), self.pin.upper())):
            with self.subTest(size=size, digest=digest), mock.patch.object(utility, "_native_update") as update:
                with self.assertRaises(ValueError):
                    utility.prepare_utf8_copy(self.source, self.target,
                                              expected_sha256=digest, expected_bytes=size)
                update.assert_not_called()
                self.assertFalse(self.target.exists())

    def test_source_hardlink_and_dot_segment_alias_are_refused(self):
        alias = self.root / "alias.exe"
        os.link(self.source, alias)
        with self.assertRaises(ValueError):
            self.prepare()
        alias.unlink()
        directory = self.root / "nested"
        directory.mkdir()
        with self.assertRaises(ValueError):
            utility.prepare_utf8_copy(directory / ".." / self.source.name, self.target,
                                      expected_sha256=self.pin, expected_bytes=len(self.raw))
        self.assertEqual(self.source.read_bytes(), self.raw)

    def test_unexpected_native_copy_mutation_fails_without_a_success_receipt(self):
        def damaged(path, language, raw):
            writer = self.write_fixture_manifest(path, language, raw)
            current = path.read_bytes()
            path.write_bytes(changed(current, 0x200, b"\x90"))
            return writer
        with mock.patch.object(utility, "_native_update", side_effect=damaged):
            with self.assertRaisesRegex(ValueError, "non-resource"):
                self.prepare()
        self.assertEqual(self.source.read_bytes(), self.raw)
        self.assertTrue(self.target.is_file())  # Unaccepted failure evidence, never executed.

    def test_original_mutation_is_denied_or_detected_under_the_retained_reader(self):
        outcomes = []
        def mutate_original(path, language, raw):
            try:
                self.source.write_bytes(changed(self.raw, 0x200, b"\x90"))
            except PermissionError:
                outcomes.append("native sharing denied")
            else:
                outcomes.append("original changed")
            return self.write_fixture_manifest(path, language, raw)
        with mock.patch.object(utility, "_native_update", side_effect=mutate_original):
            if os.name == "nt":
                report = self.prepare()
                self.assertEqual(report["status"], "DERIVED_ONLY")
                self.assertEqual(outcomes, ["native sharing denied"])
                self.assertEqual(self.source.read_bytes(), self.raw)
            else:
                with self.assertRaisesRegex(ValueError, "retained original changed"):
                    self.prepare()
                self.assertEqual(outcomes, ["original changed"])

    def test_native_success_updates_exact_id_language_and_commits_once(self):
        calls, values = [], iter(())
        class API:
            def codepage(_self):
                calls.append("codepage")
                value = next(values)
                if isinstance(value, BaseException):
                    raise value
                return value
            def begin(_self, path):
                calls.append(("begin", path))
                return 17
            def update(_self, handle, language, raw):
                calls.append(("update", handle, language, raw))
            def end(_self, handle, discard):
                calls.append(("end", handle, discard))
        completed = ["codepage", ("begin", self.target),
                     ("update", 17, 1033, b"exact manifest"), ("end", 17, False),
                     "codepage"]
        for codepage in (1252, 65001):
            calls.clear()
            values = iter((codepage, codepage))
            with self.subTest(codepage=codepage):
                observed = utility._update_with_api(self.target, 1033, b"exact manifest", API())
                self.assertEqual(observed, (codepage, codepage))
                self.assertEqual(calls, completed)
        # No owner exists on a failed initial sample. After a successful End,
        # failed or changed observations must refuse without trying End again.
        faults = [(bad, 1252, False) for bad in (0, -1, True, 2**32)]
        faults += [(1252, bad, True) for bad in (0, -1, True, 2**32, 65001)]
        faults += [(OSError("first ACP read"), 1252, False),
                   (KeyboardInterrupt("first ACP interrupted"), 1252, False),
                   (1252, OSError("final ACP read"), True),
                   (1252, KeyboardInterrupt("final ACP interrupted"), True)]
        for before, after, acquired in faults:
            calls.clear()
            values = iter((before, after))
            error = next((v for v in (before, after) if isinstance(v, BaseException)), None)
            with self.subTest(before=repr(before), after=repr(after)), self.assertRaises(
                    type(error) if error is not None else ValueError) as caught:
                utility._update_with_api(self.target, 1033, b"exact manifest", API())
            if error is not None:
                self.assertIs(caught.exception, error)
            self.assertEqual(calls, completed if acquired else ["codepage"])
            self.assertNotIn(17, utility._UNCERTAIN_UPDATES)

    def test_native_update_error_is_primary_and_failed_discard_records_uncertain_lifetime(self):
        calls, first, later = [], OSError("resource write failed"), OSError("discard failed")
        class API:
            def codepage(_self):
                return 1252
            def begin(_self, path):
                return 19
            def update(_self, *args):
                calls.append("update")
                raise first
            def end(_self, handle, discard):
                calls.append(("end", handle, discard))
                raise later
        api = API()
        try:
            with self.assertRaises(OSError) as caught:
                utility._update_with_api(self.target, 1033, b"manifest", api)
            self.assertIs(caught.exception, first)
            self.assertTrue(any("discard failed" in note for note in first.__notes__))
            self.assertIs(utility._UNCERTAIN_UPDATES[19], api)
            self.assertEqual(first.retained_resource_update["handle"], 19)
            self.assertFalse(first.retained_resource_update["retry_permitted"])
            self.assertEqual(first.retained_resource_update["lifecycle"], "UNCERTAIN_AFTER_END_FAILURE")
            self.assertEqual(calls, ["update", ("end", 19, True)])
        finally:
            utility._UNCERTAIN_UPDATES.pop(19, None)

    def test_each_begin_has_only_one_end_even_after_commit_failure_or_cancellation(self):
        cases = [
            (None, OSError("commit failed")),
            (KeyboardInterrupt("cancel update"), OSError("discard failed")),
            (ValueError("update failed"), SystemExit("interrupt closing")),
            (KeyboardInterrupt("cancel update"), None),
        ]
        for index, (update_error, end_error) in enumerate(cases):
            handle, calls = 23 + index, []
            class API:
                def codepage(_self):
                    return 1252
                def begin(_self, path):
                    calls.append("begin")
                    return handle
                def update(_self, *args):
                    calls.append("update")
                    if update_error is not None:
                        raise update_error
                def end(_self, received, discard):
                    calls.append(("end", received, discard))
                    if end_error is not None:
                        raise end_error
            api = API()
            primary = update_error if update_error is not None else end_error
            try:
                with self.subTest(index=index), self.assertRaises(type(primary)) as caught:
                    utility._update_with_api(self.target, 1033, b"manifest", api)
                self.assertIs(caught.exception, primary)
                self.assertEqual(calls, ["begin", "update", ("end", handle, update_error is not None)])
                if end_error is not None:
                    self.assertIs(utility._UNCERTAIN_UPDATES[handle], api)
                    self.assertFalse(primary.retained_resource_update["retry_permitted"])
                    self.assertTrue(primary.retained_resource_update["end_attempted"])
                    if update_error is not None:
                        self.assertTrue(any(str(end_error) in note for note in primary.__notes__))
                else:
                    self.assertNotIn(handle, utility._UNCERTAIN_UPDATES)
            finally:
                utility._UNCERTAIN_UPDATES.pop(handle, None)

    def test_copy_write_failure_keeps_primary_and_close_only_failure_still_fails(self):
        first, later = OSError("write failed"), OSError("close failed")
        class Output:
            def write(_self, raw):
                raise first
            def close(_self):
                raise later
        with mock.patch.object(Path, "open", return_value=Output()):
            with self.assertRaises(OSError) as caught:
                utility._write_copy(self.target, b"source")
        self.assertIs(caught.exception, first)
        self.assertTrue(any("close failed" in note for note in first.__notes__))
        class CloseOnly:
            def write(_self, raw):
                return len(raw)
            def flush(_self):
                pass
            def fileno(_self):
                return 123
            def close(_self):
                raise later
        with mock.patch.object(Path, "open", return_value=CloseOnly()), mock.patch.object(utility.os, "fsync"):
            with self.assertRaises(OSError) as caught:
                utility._write_copy(self.target, b"source")
        self.assertIs(caught.exception, later)

    def test_read_failure_survives_secondary_close_error_and_closes_the_real_reader(self):
        actual = self.source.open("rb")
        first = OSError("read failed")
        class Reader:
            def fileno(_self):
                return actual.fileno()
            def read(_self, _bound):
                raise first
            def close(_self):
                actual.close()
                raise OSError("read close failed")
        with mock.patch.object(utility, "_open_reader", return_value=Reader()):
            with self.assertRaises(OSError) as caught:
                utility._read(self.source)
        self.assertIs(caught.exception, first)
        self.assertTrue(actual.closed)
        self.assertTrue(any("read close failed" in note for note in first.__notes__))

    def test_actual_ctypes_wrapper_uses_unicode_and_preserves_other_resources(self):
        calls = []
        class Function:
            def __init__(self, name, result):
                self.name, self.result = name, result
            def __call__(self, *args):
                if self.name == "update":
                    handle, kind, name, language, buffer, count = args
                    calls.append((self.name, handle, kind.value, name.value, language,
                                  ctypes.string_at(buffer, count), count))
                else:
                    calls.append((self.name, *args))
                return self.result
        class Kernel:
            GetACP = Function("codepage", 1252)
            BeginUpdateResourceW = Function("begin", 31)
            UpdateResourceW = Function("update", 1)
            EndUpdateResourceW = Function("end", 1)
        kernel = Kernel()
        # Only the DLL boundary is a fixture; the shipped ctypes wrapper runs.
        with mock.patch.object(utility.os, "name", "nt"), mock.patch.object(
                utility.ctypes, "WinDLL", return_value=kernel, create=True):
            api = utility._ResourceAPI()
            observed = utility._update_with_api(self.target, 1033, b"<manifest/>", api)
        self.assertEqual(observed, (1252, 1252))
        self.assertEqual(calls, [
            ("codepage",),
            ("begin", str(self.target), False),
            ("update", 31, 24, 1, 1033, b"<manifest/>", 11),
            ("end", 31, False), ("codepage",)])
        self.assertEqual(api._begin.argtypes, [ctypes.c_wchar_p, ctypes.c_int])
        self.assertIs(api._begin.restype, ctypes.c_void_p)
        self.assertIs(api._update.argtypes[3], ctypes.c_uint16)
        self.assertIs(api._update.argtypes[5], ctypes.c_uint32)
        self.assertEqual(api._get_acp.argtypes, [])
        self.assertIs(api._get_acp.restype, ctypes.c_uint32)


if __name__ == "__main__":
    unittest.main()
