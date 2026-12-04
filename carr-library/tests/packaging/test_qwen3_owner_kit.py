"""Ordinary-file contracts for the data-only Qwen3 owner kit."""
from __future__ import annotations

import ast
from contextlib import ExitStack, contextmanager
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
import warnings
import zipfile

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("_qwen3_kit_contract", ROOT / "packaging/build_qwen3_owner_kit.py")
kit = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = kit
spec.loader.exec_module(kit)


class Qwen3OwnerKitContracts(unittest.TestCase):
    def fixture(self, root):
        original = root / "kit"
        (original / "tools").mkdir(parents=True)
        bodies = {"Setup.cmd": b"@echo off\r\n", "tools/notice.txt": "Ліцензія / License\n".encode("utf-8")}
        for name, raw in bodies.items():
            (original / name).write_bytes(raw)
        value = {"schema": "resonance-qwen3-owner-kit/1", "model": kit.ALIAS,
                 "endpoint": "http://127.0.0.1:18090", "files": kit.inventory(original)}
        (original / kit.KIT_MANIFEST).write_bytes(kit.encoded(value))
        _, expected = kit.verify_kit(original)
        archive = root / "kit.zip"
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as target:
            for name in expected:
                target.write(original / name, name)
        return original, archive, expected

    def test_packaging_import_never_loads_application_or_model_code(self):
        self.assertFalse(any(name == "carr_library" or name.startswith("carr_library.")
                             for name in sys.modules))
        self.assertFalse({"torch", "numpy", "transformers", "gguf"} & set(sys.modules))

    def test_real_template_changes_only_measured_lock_and_first_shard(self):
        path = ROOT / "packaging/qwen3-translation-setup/setup_qwen3_translation.py.in"
        raw = path.read_bytes()
        self.assertEqual(kit.SOURCE_PINS["packaging/qwen3-translation-setup/setup_qwen3_translation.py.in"],
            hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest())
        template = raw.decode("utf-8")
        entry = kit.ALIAS + "-00001-of-00003.gguf"
        rendered = kit.render_setup(template, "a" * 64, entry).decode("utf-8")
        restored = rendered.replace("LOCK_SHA256 = '" + "a" * 64 + "'",
                                    "LOCK_SHA256 = '__QWEN3_SOURCE_LOCK_SHA256__'")
        restored = restored.replace("MODEL_ENTRY = '" + entry + "'",
                                    "MODEL_ENTRY = '__QWEN3_FIRST_GGUF_FILENAME__'")
        self.assertEqual(template, restored)
        self.assertNotIn("__QWEN3_", rendered)

    def test_template_refuses_missing_or_duplicate_binding(self):
        template = "__QWEN3_SOURCE_LOCK_SHA256__ __QWEN3_FIRST_GGUF_FILENAME__"
        for damaged in (template.replace("__QWEN3_SOURCE_LOCK_SHA256__", ""),
                        template + " __QWEN3_FIRST_GGUF_FILENAME__"):
            with self.subTest(damaged=damaged), self.assertRaisesRegex(RuntimeError, "placeholder"):
                kit.render_setup(damaged, "a" * 64, "model.gguf")

    def test_template_refuses_untrusted_hash_or_path(self):
        for digest, entry in (("x" * 64, "model.gguf"), ("a" * 64, "../model.gguf"),
                              ("a" * 64, "nested/model.gguf"), ("a" * 64, "model.py")):
            with self.subTest(digest=digest, entry=entry), self.assertRaises(RuntimeError):
                kit.render_setup("", digest, entry)

    def test_actual_zip_extract_preserves_every_member_and_original_archive(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            original, archive, expected = self.fixture(root)
            before = kit.row(archive)
            receipt = kit.extract_kit(archive, expected, root / "extracted")
            self.assertEqual(before, receipt)
            self.assertEqual(before, kit.row(archive))
            self.assertEqual(kit.inventory(original), kit.inventory(root / "extracted"))
            self.assertEqual((original / "tools/notice.txt").read_bytes(),
                             (root / "extracted/tools/notice.txt").read_bytes())

    def test_existing_output_refuses_without_mutating_its_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _, archive, expected = self.fixture(root)
            existing = root / "existing"
            existing.mkdir()
            (existing / "sentinel").write_bytes(b"retain")
            with self.assertRaisesRegex(RuntimeError, "new directory"):
                kit.extract_kit(archive, expected, existing)
            self.assertEqual(b"retain", (existing / "sentinel").read_bytes())
            self.assertEqual({"sentinel"}, {path.name for path in existing.iterdir()})

    def test_relative_names_reject_traversal_and_windows_aliases(self):
        for value in ("", "/absolute", "a/../b", "a/./b", "a//b", "C:stream", "a\\b", "a.", "a "):
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                kit.relative(value)
        self.assertEqual("tools/qwen3-translation-setup/source-lock.json",
                         kit.relative("tools/qwen3-translation-setup/source-lock.json"))

    def test_archive_rejects_duplicate_or_unlisted_members(self):
        for names in (("a", "a"), ("a", "b")):
            with self.subTest(names=names):
                storage = io.BytesIO()
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    with zipfile.ZipFile(storage, "w") as archive:
                        for name in names:
                            archive.writestr(name, b"x")
                with zipfile.ZipFile(io.BytesIO(storage.getvalue())) as archive:
                    with self.assertRaisesRegex(RuntimeError, "inventory"):
                        kit.check_archive(archive, {"a": {"bytes": 1, "sha256": hashlib.sha256(b"x").hexdigest()}})

    def test_archive_hash_failure_is_not_size_only_admission(self):
        storage = io.BytesIO()
        with zipfile.ZipFile(storage, "w") as archive:
            archive.writestr("a", b"b")
        with zipfile.ZipFile(io.BytesIO(storage.getvalue())) as archive:
            with self.assertRaisesRegex(RuntimeError, "bytes differ"):
                kit.check_archive(archive, {"a": {"bytes": 1, "sha256": hashlib.sha256(b"a").hexdigest()}})

    def test_archive_link_member_is_rejected_without_extraction(self):
        storage = io.BytesIO()
        info = zipfile.ZipInfo("link")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        with zipfile.ZipFile(storage, "w") as archive:
            archive.writestr(info, b"target")
        with zipfile.ZipFile(io.BytesIO(storage.getvalue())) as archive:
            with self.assertRaisesRegex(RuntimeError, "Unsafe"):
                kit.check_archive(archive, {"link": {"bytes": 6, "sha256": hashlib.sha256(b"target").hexdigest()}})

    def test_complete_kit_refuses_missing_changed_or_extra_files(self):
        for change in ("missing", "changed", "extra"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as temporary:
                original, _, _ = self.fixture(Path(temporary))
                target = original / "tools/notice.txt"
                if change == "missing":
                    target.unlink()
                elif change == "changed":
                    raw = target.read_bytes()
                    target.write_bytes(b"X" + raw[1:])
                else:
                    (original / "unlisted").write_bytes(b"x")
                with self.assertRaisesRegex(RuntimeError, "Complete owner-kit"):
                    kit.verify_kit(original)

    def test_plain_input_rejects_real_hard_link(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first, second = root / "first", root / "second"
            first.write_bytes(b"same underlying file")
            os.link(first, second)
            with self.assertRaisesRegex(RuntimeError, "Hard-linked"):
                kit.plain(first)

    def test_local_copy_checks_original_and_destination_hashes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, destination = root / "source", root / "destination"
            source.write_bytes("Оригінальна ліцензія\n".encode("utf-8"))
            expected = kit.row(source)
            kit.copy_exact(source, destination, expected)
            self.assertEqual(expected, kit.row(source))
            self.assertEqual(expected, kit.row(destination))
            source.write_bytes(b"changed")
            with self.assertRaisesRegex(RuntimeError, "differs"):
                kit.copy_exact(source, root / "refused", expected)
            self.assertFalse((root / "refused").exists())

    def test_unpinned_conversion_receipt_is_rejected_before_model_read(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "qwen3-converted-inputs.json").write_bytes(b'{"schema":"untrusted"}\n')
            with self.assertRaisesRegex(RuntimeError, "independently pinned"):
                kit.admitted_conversion(root, "0" * 64, {})

    def test_duplicate_or_nonfinite_source_metadata_is_rejected(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}'):
            with self.subTest(raw=raw), self.assertRaises((RuntimeError, ValueError)):
                kit.decode(raw)


class Qwen3RecipeOwnerContracts(unittest.TestCase):
    def fixture(self, root):
        support = root / "support"
        support.mkdir()
        entry = kit.ALIAS + "-00001-of-00003.gguf"
        notice = b"Original licensed notice\n"
        (support / "notice.txt").write_bytes(notice)
        lock = {"schema": "resonance-qwen3-translation-source/1",
                "model": {"alias": kit.ALIAS, "entry": entry, "revision": kit.REVISION,
                          "files": {entry: {"bytes": 4, "sha256": hashlib.sha256(b"gguf").hexdigest()}}},
                "runtime": {"archive": {"name": "runtime.zip", "bytes": 3,
                                       "sha256": hashlib.sha256(b"zip").hexdigest()}},
                "notices": {"notice.txt": {"bytes": len(notice),
                                           "sha256": hashlib.sha256(notice).hexdigest()}}}
        raw = kit.encoded(lock)
        (support / "source-lock.json").write_bytes(raw)
        template_path = ROOT / "packaging/qwen3-translation-setup/setup_qwen3_translation.py.in"
        rendered = kit.render_setup(template_path.read_text(encoding="utf-8"),
                                    hashlib.sha256(raw).hexdigest(), entry)
        parsed = ast.parse(rendered, filename="generated-qwen3-owner-setup.py")
        constants = {"LOCK_SHA256", "MODEL_ENTRY", "ENDPOINT", "MANIFEST", "MODEL", "MAX_SMALL"}
        functions = {"inputs", "_files", "_manifest", "verified_runtime"}
        selected = [node for node in parsed.body
                    if (isinstance(node, ast.FunctionDef) and node.name in functions)
                    or (isinstance(node, ast.Assign) and len(node.targets) == 1
                        and isinstance(node.targets[0], ast.Name) and node.targets[0].id in constants)]
        self.assertEqual(len(selected), len(constants) + len(functions))
        def forbidden(*args, **kwargs):
            raise AssertionError("An old recipe must be refused before runtime payload admission.")
        namespace = {"SUPPORT": support, "hashlib": hashlib, "os": os,
                     "_read": kit.read, "_decode": kit.decode,
                     "translation_qwen": SimpleNamespace(ADAPTER="qwen3-local-translation",
                         MODEL=kit.ALIAS, PROTOCOL="qwen3-2507-translation-native-chatml/2"),
                     "ExitStack": ExitStack, "contextmanager": contextmanager,
                     "plain": kit.plain, "verified_reader": lambda path: path.open("rb"),
                     "_external": lambda path: path, "_inventory": forbidden, "_hold": forbidden}
        exec(compile(ast.Module(body=selected, type_ignores=[]), "generated-qwen3-owner-setup.py", "exec"),
             namespace)
        return namespace, lock, raw, support

    def test_generated_setup_accepts_current_recipe_and_records_its_manifest_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            namespace, lock, raw, support = self.fixture(Path(temporary))
            before = kit.inventory(support)
            self.assertEqual((lock, raw), namespace["inputs"]())
            manifest = namespace["_manifest"](lock, raw)
            self.assertEqual("qwen3-2507-translation-native-chatml/2", manifest["protocol"])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), manifest["source_lock_sha256"])
            self.assertEqual(kit.REVISION, manifest["model_revision"])
            self.assertEqual(namespace["_files"](lock, raw), manifest["files"])
            self.assertEqual(before, kit.inventory(support))

    def test_generated_setup_refuses_old_unknown_or_untyped_protocol_without_input_mutation(self):
        with tempfile.TemporaryDirectory() as temporary:
            namespace, _, _, support = self.fixture(Path(temporary))
            before = kit.inventory(support)
            for protocol in ("qwen3-2507-translation-native-chatml/1",
                             "qwen3-2507-translation-native-chatml/3", "", None, True):
                with self.subTest(protocol=protocol):
                    namespace["translation_qwen"].PROTOCOL = protocol
                    with self.assertRaisesRegex(ValueError, "adapter differs"):
                        namespace["inputs"]()
                    self.assertEqual(before, kit.inventory(support))

    def test_old_runtime_manifest_is_refused_before_any_payload_hold_or_relabel(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            namespace, lock, raw, _ = self.fixture(root)
            manifest = namespace["_manifest"](lock, raw)
            manifest["protocol"] = "qwen3-2507-translation-native-chatml/1"
            runtime = root / "old-runtime"
            runtime.mkdir()
            path = runtime / namespace["MANIFEST"]
            original = kit.encoded(manifest)
            path.write_bytes(original)
            before = kit.inventory(runtime)
            with self.assertRaisesRegex(ValueError, "manifest differs"):
                with namespace["verified_runtime"](path):
                    self.fail("An old runtime was admitted.")
            self.assertEqual(original, path.read_bytes())
            self.assertEqual(before, kit.inventory(runtime))


if __name__ == "__main__":
    unittest.main()
