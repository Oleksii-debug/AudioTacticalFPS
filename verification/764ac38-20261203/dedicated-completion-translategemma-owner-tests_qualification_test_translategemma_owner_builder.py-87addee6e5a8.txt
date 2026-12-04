"""Finite real-file TranslateGemma Q6 kit contracts; no model, DLL load or native execution."""
from __future__ import annotations

from contextlib import contextmanager
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import struct
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "_translategemma_builder_contract_subject", ROOT / "packaging/build_translategemma_owner_kit.py")
assert SPEC is not None and SPEC.loader is not None
subject = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(subject)
PE_SPEC = importlib.util.spec_from_file_location(
    "_translategemma_builder_data_parser", ROOT / "scripts/qualification/translategemma12/inspect_native_pe.py")
assert PE_SPEC is not None and PE_SPEC.loader is not None
pe = importlib.util.module_from_spec(PE_SPEC)
PE_SPEC.loader.exec_module(pe)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def identity(raw):
    return {"bytes": len(raw), "sha256": sha(raw)}


def write(root, name, raw):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return path


def archive_bytes(members, *, compression=zipfile.ZIP_STORED):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=compression) as archive:
        for name, raw in members.items():
            archive.writestr(name, raw)
    return output.getvalue()


def pe_image(label):
    """A finite PE32+ data image with no imports or executable entry point."""
    raw = bytearray(0x400)
    raw[:2] = b"MZ"
    struct.pack_into("<I", raw, 0x3c, 0x80)
    raw[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", raw, 0x84, 0x8664, 1, 0, 0, 0, 240, 0x2022)
    struct.pack_into("<H", raw, 0x98, 0x20b)
    struct.pack_into("<Q", raw, 0x98 + 24, 0x180000000)
    struct.pack_into("<I", raw, 0x98 + 60, 0x200)
    struct.pack_into("<I", raw, 0x98 + 108, 0)
    raw[0x188:0x190] = b".rdata\0\0"
    struct.pack_into("<IIII", raw, 0x190, 0x200, 0x1000, 0x200, 0x200)
    marker = label.encode("ascii")
    raw[0x220:0x220 + len(marker)] = marker
    return bytes(raw)


def image(*, imports=(), delay=(), exports=()):
    return {"machine": 0x8664, "format": "PE32+", "image_base": 0x180000000,
            "section_count": 1, "imports": list(imports), "delay_imports": list(delay),
            "exports": list(exports), "execution": "NOT_RUN"}


def imported(dll, *, names=(), ordinals=()):
    return {"dll": dll, "names": list(names), "ordinals": list(ordinals)}


def exported(number, *names, forwarder=None):
    return {"ordinal": number, "names": list(names), "forwarder": forwarder}


class TranslateGemmaOwnerBuilderContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.root = Path(self.temporary.name).resolve(strict=True)

    def tearDown(self):
        self.temporary.cleanup()

    def kit(self, name="kit"):
        root = self.root / name
        root.mkdir()
        support = "tools/translategemma12-setup/"
        files = {
            "translategemma12-owner.ps1": b"# Public synthetic launcher; never run.\n",
            "SetupTranslateGemma12.cmd": b"@rem Public synthetic Setup; never run.\n",
            "StartTranslateGemma12.cmd": b"@rem Public synthetic Start; never run.\n",
            "START_UK_EN.txt": "Публічний тест пакування.\n".encode(),
            support + "source-lock.json": b'{"scope":"synthetic contract only"}\n',
            support + "setup_translategemma_translation.py": b'raise AssertionError("Never execute this fixture")\n',
            support + "translategemma_inputs.py": b'raise AssertionError("Never import this fixture")\n',
            support + subject.RUNTIME_ARCHIVE: archive_bytes({
                "public/empty_initializer.py": b"", "public/data.txt": b"Exact public bytes\n"}),
            support + "MODEL-LICENSE.html": b"Public synthetic notice\n",
            support + "MODEL-CARD.md": b"Public synthetic model metadata, no weights\n",
            support + "RUNTIME-LICENSE.txt": b"Public synthetic runtime notice\n",
            support + "RUNTIME_COMPONENTS.json": b'{"native_execution":"NOT_RUN"}\n',
        }
        for path, raw in files.items():
            write(root, path, raw)
        value = {
            "schema": "resonance-translategemma12-owner-kit/1", "engine": subject.ENGINE,
            "model_label": subject.MODEL, "protocol": subject.PROTOCOL,
            "endpoint": subject.ENDPOINT, "application_commit": subject.APP,
            "application_tree": subject.TREE, "model_payload_included": False,
            "owner_setup_downloads_fixed_model": True,
            "files": {path: identity(raw) for path, raw in files.items()},
            "native64": "PENDING", "linguistic_quality": "NOT_REVIEWED"}
        write(root, subject.KIT_MANIFEST, subject.encoded(value))
        return root, value

    def closure(self, reports, *, folder="closure"):
        root = self.root / folder
        (root / "native").mkdir(parents=True)
        markers = {}
        for name, report in reports.items():
            raw = ("Public synthetic PE report key: " + name).encode()
            write(root / "native", name, raw)
            markers[raw] = copy.deepcopy(report)
        reads = []
        def parse(raw):
            reads.append(raw)
            return SimpleNamespace(report=lambda: copy.deepcopy(markers[raw]))
        return root, SimpleNamespace(PE=parse, requirement_map=pe.requirement_map), reads

    def core(self, *, folder="core"):
        root = self.root / folder
        supplement = root / "native-runtime"
        dlls = {"msvcp140.dll": pe_image("public msvcp140"),
                "msvcp140_1.dll": pe_image("public msvcp140_1")}
        host = {"vcruntime140.dll": pe_image("public vcruntime140"),
                "vcruntime140_1.dll": pe_image("public vcruntime140_1")}
        for name, raw in dlls.items():
            write(supplement, "bin/" + name, raw)
        for name, raw in host.items():
            write(root, "runtime/" + name, raw)
        notices = {
            "LICENSE.rtf": b"Public synthetic original Microsoft notice\n",
            "metadata/sources.json": b'{"scope":"synthetic original provenance"}\n',
            "runtime-manifest.json": b'{"scope":"synthetic supplemental manifest"}\n',
        }
        for name, raw in notices.items():
            write(supplement, name, raw)
        bundle = {"schema": 1, "target": "Windows x64 / CPython 3.11",
                  "bundled_python": True, "bundled_native_runtime": True,
                  "files": {"runtime/" + name: sha(raw) for name, raw in host.items()}}
        write(root, "bundle-manifest.json", subject.encoded(bundle))
        expected = {"bin/" + name: identity(raw) for name, raw in dlls.items()}
        expected.update({name: identity(raw) for name, raw in notices.items()})
        calls = []
        def admit(actual):
            self.assertEqual(actual, root)
            calls.append("admit")
            return supplement, sha((root / "bundle-manifest.json").read_bytes())
        def verify(actual):
            self.assertEqual(actual, supplement)
            calls.append("verify")
            self.assertEqual(subject.inventory(actual), expected)
            return {"status": "PASS", "scope": "Synthetic finite data fixture",
                    "files": copy.deepcopy(expected)}
        def check_pe(raw):
            calls.append("pe")
            self.assertEqual(pe.PE(raw).report()["machine"], 0x8664)
        helper = SimpleNamespace(
            DLLS={name: (len(raw), sha(raw)) for name, raw in dlls.items()},
            HOST_DLLS={name: sha(raw) for name, raw in host.items()},
            FILES=set(expected) - {"runtime-manifest.json"}, MANIFEST="runtime-manifest.json",
            _bundle_admission=admit, verify_native_runtime=verify, _pe_x64_bytes=check_pe)
        args = SimpleNamespace(core=root, application_checkout=self.root / "unused-application")
        @contextmanager
        def verifier(actual):
            self.assertIs(actual, args)
            yield helper
        return args, helper, verifier, bundle, expected, calls

    def test_exact_thirteen_member_kit_roundtrips_all_bytes_without_execution(self):
        root, value = self.kit()
        manifest, expected = subject.verify_kit(root)
        self.assertEqual(manifest, value)
        self.assertEqual(len(expected), 13)
        archive = self.root / "kit.zip"
        before = subject.inventory(root)
        archive_row = subject.make_archive(root, expected, archive)
        extracted = self.root / "extracted"
        self.assertEqual(subject.extract_kit(archive, expected, extracted), archive_row)
        self.assertEqual(subject.verify_kit(extracted), (value, expected))
        self.assertEqual(subject.inventory(root), before)
        self.assertEqual(subject.inventory(extracted), expected)
        self.assertFalse(value["model_payload_included"])
        self.assertEqual(value["native64"], "PENDING")
        self.assertEqual(value["linguistic_quality"], "NOT_REVIEWED")
        self.assertFalse(any(path.suffix.casefold() in (".gguf", ".safetensors", ".whl")
                             for path in extracted.rglob("*") if path.is_file()))

    def test_empty_files_are_real_bytes_and_existing_outputs_are_preserved(self):
        root = self.root / "empty-source"
        root.mkdir()
        write(root, "empty/__init__.py", b"")
        write(root, "data.bin", b"\0public\xff")
        expected = subject.inventory(root)
        archive = self.root / "empty.zip"
        subject.make_archive(root, expected, archive)
        with zipfile.ZipFile(archive) as packed:
            subject.check_archive(packed, expected)
            self.assertEqual(packed.read("empty/__init__.py"), b"")
        before = archive.read_bytes()
        with self.assertRaises(FileExistsError):
            subject.make_archive(root, expected, archive)
        self.assertEqual(archive.read_bytes(), before)
        kit, _ = self.kit()
        _, kit_rows = subject.verify_kit(kit)
        kit_zip = self.root / "other-kit.zip"
        subject.make_archive(kit, kit_rows, kit_zip)
        existing = self.root / "existing"
        existing.mkdir()
        sentinel = write(existing, "unchanged.txt", b"Existing unrelated file")
        with self.assertRaisesRegex(RuntimeError, "new directory"):
            subject.extract_kit(kit_zip, kit_rows, existing)
        self.assertEqual(sentinel.read_bytes(), b"Existing unrelated file")

    def test_equal_length_tamper_unknown_file_and_incomplete_archive_are_refused(self):
        root, _ = self.kit()
        _, expected = subject.verify_kit(root)
        target = root / "START_UK_EN.txt"
        original = target.read_bytes()
        target.write_bytes(bytes([original[0] ^ 1]) + original[1:])
        with self.assertRaisesRegex(RuntimeError, "complete small owner-kit bytes"):
            subject.verify_kit(root)
        target.write_bytes(original)
        write(root, "unlisted.txt", b"unlisted")
        with self.assertRaisesRegex(RuntimeError, "complete small owner-kit bytes"):
            subject.verify_kit(root)
        (root / "unlisted.txt").unlink()
        raw = archive_bytes({name: (root / name).read_bytes() for name in expected
                             if name != "START_UK_EN.txt"})
        with zipfile.ZipFile(io.BytesIO(raw)) as packed, self.assertRaisesRegex(RuntimeError, "member set"):
            subject.check_archive(packed, expected)
        members = {name: (root / name).read_bytes() for name in expected}
        members["START_UK_EN.txt"] = bytes([original[0] ^ 1]) + original[1:]
        with zipfile.ZipFile(io.BytesIO(archive_bytes(members))) as packed, self.assertRaises(RuntimeError):
            subject.check_archive(packed, expected)

    def test_identity_and_weight_boundary_refuse_self_consistent_relabelled_manifests(self):
        root, original = self.kit()
        for key, value in (("schema", "other/1"), ("engine", "other"),
                           ("model_label", "other"), ("protocol", "other/1"),
                           ("endpoint", "http://127.0.0.1:18092"),
                           ("model_payload_included", True),
                           ("owner_setup_downloads_fixed_model", False)):
            changed = copy.deepcopy(original)
            changed[key] = value
            write(root, subject.KIT_MANIFEST, subject.encoded(changed))
            with self.subTest(key=key), self.assertRaisesRegex(RuntimeError, "owner-kit identity"):
                subject.verify_kit(root)
        changed = copy.deepcopy(original)
        path = root / "START_UK_EN.txt"
        raw = path.read_bytes()
        path.unlink()
        write(root, "weights.gguf", raw)
        changed["files"]["weights.gguf"] = changed["files"].pop("START_UK_EN.txt")
        write(root, subject.KIT_MANIFEST, subject.encoded(changed))
        with self.assertRaisesRegex(RuntimeError, "weight boundary"):
            subject.verify_kit(root)

    def test_archive_paths_types_aliases_and_crc_are_checked_as_real_data(self):
        for name in ("../outside", "/absolute", "a/../b", "a\\b", "C:drive",
                     "a/./b", "CON.txt", "a. /b", "dir/", "bad\0name"):
            with self.subTest(name=name), self.assertRaises(RuntimeError):
                subject.relative(name)
        raw = b"public data"
        for mode in (stat.S_IFLNK | 0o777, stat.S_IFDIR | 0o755):
            output = io.BytesIO()
            item = zipfile.ZipInfo("member.txt")
            item.create_system = 3
            item.external_attr = mode << 16
            with zipfile.ZipFile(output, "w") as packed:
                packed.writestr(item, raw)
            with zipfile.ZipFile(io.BytesIO(output.getvalue())) as packed:
                with self.subTest(mode=mode), self.assertRaisesRegex(RuntimeError, "Unsafe archive member"):
                    subject.check_archive(packed, {"member.txt": identity(raw)})
        stored = bytearray(archive_bytes({"member.txt": raw}))
        with zipfile.ZipFile(io.BytesIO(stored)) as packed:
            info = packed.getinfo("member.txt")
            offset = info.header_offset + 30 + len(info.filename.encode()) + len(info.extra)
        stored[offset] ^= 1
        with zipfile.ZipFile(io.BytesIO(stored)) as packed, self.assertRaises(zipfile.BadZipFile):
            subject.check_archive(packed, {"member.txt": identity(raw)})
        aliases = self.root / "aliases"
        aliases.mkdir()
        write(aliases, "same.txt", raw)
        # Explicit directory-enumeration data exercises the casefold guard
        # on both filesystem kinds, before a second aliased file is read.
        with patch.object(subject.os, "walk", return_value=[
                (str(aliases), [], ["same.txt", "SAME.txt"])]):
            with self.assertRaisesRegex(RuntimeError, "Case-colliding"):
                subject.inventory(aliases)

    def test_native_extraction_requires_full_exact_nonempty_members_and_new_root(self):
        members = {"llama-server.exe": pe_image("public server"),
                   "licenses/NOTICE.txt": b"Public native notice\n"}
        original_archive = archive_bytes(members)
        archive = write(self.root, "native.zip", original_archive)
        expected = {name: identity(raw) for name, raw in members.items()}
        output = self.root / "native-output"
        before = subject.row(archive)
        self.assertEqual(subject.extract_native(archive, expected, output), before)
        self.assertEqual(subject.inventory(output), expected)
        with self.assertRaisesRegex(RuntimeError, "new directory"):
            subject.extract_native(archive, expected, output)
        empty_archive = write(self.root, "empty-native.zip", archive_bytes({"empty.dll": b""}))
        with self.assertRaisesRegex(RuntimeError, "Invalid exact file identity"):
            subject.extract_native(empty_archive, {"empty.dll": identity(b"")},
                                   self.root / "empty-native-output")
        self.assertEqual(archive.read_bytes(), original_archive)

    def test_copy_hash_hardlink_and_no_replace_checks_preserve_existing_files(self):
        source = write(self.root, "source.bin", b"exact finite data")
        expected = subject.row(source)
        target = self.root / "copy.bin"
        subject.copy_exact(source, target, expected)
        self.assertEqual(target.read_bytes(), source.read_bytes())
        with self.assertRaises(FileExistsError):
            subject.copy_exact(source, target, expected)
        missing = self.root / "not-created.bin"
        with self.assertRaisesRegex(RuntimeError, "admitted bytes"):
            subject.copy_exact(source, missing, {**expected, "sha256": "0" * 64})
        self.assertFalse(missing.exists())
        link = self.root / "hardlink.bin"
        os.link(source, link)
        with self.assertRaisesRegex(RuntimeError, "Hard-linked"):
            subject.digest(source)
        self.assertEqual(source.read_bytes(), target.read_bytes())

    def test_mid_archive_input_mutation_is_not_accepted_after_valid_zip_bytes(self):
        root = self.root / "mutating"
        root.mkdir()
        target = write(root, "public.txt", b"original public")
        expected = subject.inventory(root)
        original_write = zipfile.ZipFile.write
        def changed_after_write(archive, path, arcname=None, *args, **kwargs):
            result = original_write(archive, path, arcname, *args, **kwargs)
            Path(path).write_bytes(b"changed! public")
            return result
        with patch.object(subject.zipfile.ZipFile, "write", changed_after_write):
            with self.assertRaisesRegex(RuntimeError, "Archive input bytes changed"):
                subject.make_archive(root, expected, self.root / "mutated.zip")
        self.assertNotEqual(subject.row(target), expected["public.txt"])

    def test_actual_template_is_compiled_only_and_requires_exactly_one_bound_slot(self):
        path = ROOT / "packaging/translategemma12-setup/setup_translategemma_translation.py.in"
        template = path.read_text(encoding="utf-8")
        rendered = subject.render_setup(template, "a" * 64)
        self.assertNotIn(b"__TRANSLATEGEMMA12_", rendered)
        self.assertIn(("a" * 64).encode(), rendered)
        synthetic = 'raise AssertionError("Template must never execute")\nLOCK = "__TRANSLATEGEMMA12_SOURCE_LOCK_SHA256__"\n'
        self.assertIn(b"raise AssertionError", subject.render_setup(synthetic, "b" * 64))
        for value, digest_value in (
                ("no slot", "a" * 64),
                (synthetic + synthetic, "a" * 64),
                (synthetic + 'OTHER = "__TRANSLATEGEMMA12_UNBOUND__"\n', "a" * 64),
                (synthetic, "A" * 64), (synthetic, "short")):
            with self.subTest(value=value[:20], digest=digest_value), self.assertRaises(RuntimeError):
                subject.render_setup(value, digest_value)

    def test_unadmitted_helper_source_is_refused_before_compile_or_execution(self):
        with patch.object(subject, "APP", "@@UNBOUND_APPLICATION@@"), \
                patch.object(subject, "git", side_effect=AssertionError("Unbound source must fail first")), \
                self.assertRaisesRegex(RuntimeError, "not bound"):
            subject.source_files(SimpleNamespace())
        raw = b'raise AssertionError("Unadmitted helper must never execute")\n'
        path = write(self.root, "unadmitted.py", raw)
        with patch.object(subject, "compile", create=True) as compiler:
            with self.assertRaisesRegex(RuntimeError, "helper changed"):
                subject.pinned_module(path, "0" * 40, "_synthetic_never")
            compiler.assert_not_called()
        clean = write(self.root, "admitted.py", b'VALUE = "public source-only fixture"\n')
        loaded = subject.pinned_module(clean, git_blob(clean.read_bytes()), "_synthetic_admitted")
        self.assertEqual(loaded.VALUE, "public source-only fixture")
        empty = write(self.root, "empty.py", b"")
        with self.assertRaisesRegex(RuntimeError, "Metadata exceeds"):
            subject.pinned_module(empty, git_blob(b""), "_synthetic_empty")

    def test_crt_helper_namespace_is_source_bound_and_removed_on_success_or_failure(self):
        root = self.root / "application"
        metadata = write(root, "carr-library/src/carr_library/native_file_metadata.py", b"VALUE = 7\n")
        runtime = write(root, "carr-library/src/carr_library/native_runtime.py",
                        b"from .native_file_metadata import VALUE\nRESULT = VALUE + 1\n")
        pins = {
            "src/carr_library/native_file_metadata.py": git_blob(metadata.read_bytes()),
            "src/carr_library/native_runtime.py": git_blob(runtime.read_bytes())}
        args = SimpleNamespace(application_checkout=root)
        namespace = "_translategemma12_packaging_crt_sources"
        names = [namespace, namespace + ".native_file_metadata", namespace + ".native_runtime"]
        self.assertFalse(any(name in sys.modules for name in names))
        with patch.object(subject, "APPLICATION_PINS", pins):
            with subject.crt_verifier(args) as helper:
                self.assertEqual(helper.RESULT, 8)
                self.assertTrue(all(name in sys.modules for name in names))
            self.assertFalse(any(name in sys.modules for name in names))
            runtime.write_bytes(b'raise AssertionError("Changed source must not execute")\n')
            with self.assertRaisesRegex(RuntimeError, "data-verification source changed"):
                with subject.crt_verifier(args):
                    self.fail("Changed source must not yield a helper.")
            self.assertFalse(any(name in sys.modules for name in names))
            sentinel = object()
            with patch.dict(sys.modules, {namespace: sentinel}):
                with self.assertRaisesRegex(RuntimeError, "namespace is occupied"):
                    with subject.crt_verifier(args):
                        self.fail("An existing namespace must remain untouched.")
                self.assertIs(sys.modules[namespace], sentinel)

    def test_exact_four_core_crt_files_and_all_original_notices_remain_separate(self):
        args, helper, verifier, bundle, supplement, calls = self.core()
        self.assertNotIn("source_commit", bundle)
        self.assertNotIn("source_tree", bundle)
        with patch.object(subject, "crt_verifier", verifier):
            files, report = subject.core_crt(args)
        self.assertEqual({Path(name).name for name in files if name.startswith("native/")},
                         {"msvcp140.dll", "msvcp140_1.dll", "vcruntime140.dll", "vcruntime140_1.dll"})
        self.assertEqual({name.removeprefix("notices/core-crt/") for name in files
                          if name.startswith("notices/core-crt/")}, set(supplement))
        for name, value in files.items():
            self.assertEqual(subject.row(value["source"]), report["files"][name])
        self.assertEqual(calls, ["admit", "verify", "pe", "pe", "admit"])
        self.assertEqual(report["bundle_manifest_sha256"],
                         sha((args.core / "bundle-manifest.json").read_bytes()))
        self.assertEqual(report["supplement"]["scope"], "Synthetic finite data fixture")
        self.assertNotIn("native_execution", report)
        self.assertNotIn("application_commit", report)

    def test_core_schema_selected_host_hash_and_complete_four_dll_set_are_required(self):
        variants = ("schema-bool", "target", "bundled-python", "host-hash", "extra-dll")
        for index, variant in enumerate(variants):
            args, helper, verifier, bundle, supplement, calls = self.core(folder="core-" + str(index))
            if variant == "schema-bool":
                bundle["schema"] = True
            elif variant == "target":
                bundle["target"] = "another runtime"
            elif variant == "bundled-python":
                bundle["bundled_python"] = False
            elif variant == "host-hash":
                bundle["files"]["runtime/vcruntime140.dll"] = "0" * 64
            else:
                raw = pe_image("extra")
                write(args.core / "native-runtime", "bin/extra.dll", raw)
                helper.DLLS["extra.dll"] = (len(raw), sha(raw))
                supplement["bin/extra.dll"] = identity(raw)
                helper.FILES.add("bin/extra.dll")
            write(args.core, "bundle-manifest.json", subject.encoded(bundle))
            with self.subTest(variant=variant), patch.object(subject, "crt_verifier", verifier):
                with self.assertRaises(RuntimeError):
                    subject.core_crt(args)

    def test_shipped_named_ordinal_and_delay_imports_resolve_without_loading_pe(self):
        reports = {
            "llama-server.exe": image(
                imports=[imported("Bridge.DLL", names=["Run"], ordinals=[7])],
                delay=[imported("bridge.dll", names=["Later"])]),
            "bridge.dll": image(exports=[exported(1, "Run"), exported(7), exported(9, "Later")])}
        root, parser, reads = self.closure(reports)
        with patch.object(subject, "WINDOWS_SYSTEM_DLLS", frozenset()):
            result = subject.native_closure(root, parser)
        self.assertEqual(len(reads), 2)
        self.assertEqual(result["checked_shipped_symbols"], 3)
        self.assertEqual(result["windows_system_dlls"], [])
        self.assertEqual(result["requirements"]["bridge.dll"]["kinds"], ["delay_imports", "imports"])
        self.assertEqual(result["native_execution"], "NOT_RUN")
        self.assertEqual(result["host_visual_studio"], "NOT_USED")

    def test_forwarders_resolve_exact_names_ordinals_and_preserve_file_hashes(self):
        reports = {
            "llama-server.exe": image(imports=[imported("first.dll", names=["Run", "Ordinal"])]),
            "first.dll": image(exports=[
                exported(1, "Run", forwarder="Second.Target"),
                exported(2, "Ordinal", forwarder="Second.#7")]),
            "second.dll": image(exports=[exported(1, "Target"), exported(7)])}
        root, parser, reads = self.closure(reports)
        result = subject.native_closure(root, parser)
        self.assertEqual(result["checked_shipped_symbols"], 4)
        self.assertEqual(set(result["image_files"]), set(reports))
        for name, value in result["image_files"].items():
            self.assertEqual(value, subject.row(root / "native" / name))
        self.assertIn("actual installed native run remains required", result["system_symbol_resolution"])
        self.assertEqual(len(reads), 3)

    def test_missing_ambiguous_cyclic_and_invalid_forwarded_symbols_are_refused(self):
        variants = ("missing-name", "missing-ordinal", "duplicate-name", "duplicate-ordinal",
                    "cycle", "invalid-forwarder", "invalid-ordinal", "depth")
        for index, variant in enumerate(variants):
            reports = {
                "llama-server.exe": image(imports=[imported("bridge.dll", names=["Run"])]),
                "bridge.dll": image(exports=[exported(1, "Run")])}
            if variant == "missing-name":
                reports["bridge.dll"]["exports"][0]["names"] = ["Other"]
            elif variant == "missing-ordinal":
                reports["llama-server.exe"]["imports"] = [imported("bridge.dll", ordinals=[7])]
            elif variant == "duplicate-name":
                reports["bridge.dll"]["exports"].append(exported(2, "Run"))
            elif variant == "duplicate-ordinal":
                reports["bridge.dll"]["exports"].append(exported(1, "Other"))
            elif variant == "cycle":
                reports["bridge.dll"]["exports"][0]["forwarder"] = "Bridge.Run"
            elif variant == "invalid-forwarder":
                reports["bridge.dll"]["exports"][0]["forwarder"] = "MissingSeparator"
            elif variant == "invalid-ordinal":
                reports["bridge.dll"]["exports"][0]["forwarder"] = "Bridge.#x"
            else:
                reports["bridge.dll"]["exports"][0]["forwarder"] = "chain0.Run"
                for number in range(33):
                    reports["chain" + str(number) + ".dll"] = image(exports=[
                        exported(1, "Run", forwarder=("chain" + str(number + 1) + ".Run")
                                 if number < 32 else None)])
            root, parser, reads = self.closure(reports, folder="negative-" + str(index))
            with self.subTest(variant=variant), self.assertRaises(RuntimeError):
                subject.native_closure(root, parser)
            self.assertTrue(reads)

    def test_unbound_or_unknown_system_dlls_refuse_without_host_path_search(self):
        reports = {"llama-server.exe": image(imports=[
            imported("KERNEL32.dll", names=["Sleep"])])}
        root, parser, reads = self.closure(reports)
        write(root, "unrelated-host/KERNEL32.dll", b"Must not be searched or loaded")
        with patch.object(subject, "WINDOWS_SYSTEM_DLLS", frozenset()), self.assertRaisesRegex(
                RuntimeError, "not shipped or admitted"):
            subject.native_closure(root, parser)
        with patch.object(subject, "WINDOWS_SYSTEM_DLLS", frozenset({"kernel32.dll"})):
            result = subject.native_closure(root, parser)
        self.assertEqual(result["windows_system_dlls"], ["kernel32.dll"])
        self.assertEqual(result["checked_shipped_symbols"], 0)
        self.assertEqual(result["native_execution"], "NOT_RUN")
        self.assertTrue(result["system_symbol_resolution"].startswith("OS_CONTRACT;"))
        self.assertEqual(result["host_visual_studio"], "NOT_USED")

    def test_original_full_native_inspection_keeps_metadata_only_scope_and_rechecks_bytes(self):
        for raw in (b'{"field":1,"field":2}', b'{"field":NaN}'):
            with self.subTest(raw=raw), self.assertRaises((RuntimeError, ValueError)):
                subject.decode(raw)
        source = self.root / "qualification"
        path = source / (subject.PREFIX + "input-inspection.json")
        files = {f"public/{number:02d}.txt": ("fixed-" + str(number)).encode()
                 for number in range(52)}
        raw_archive = archive_bytes(files)
        archive = write(self.root, "official-native-fixture.zip", raw_archive)
        inventory = {"files": {name: identity(raw) for name, raw in files.items()},
                     "file_count": 52, "all_crc_checked": True,
                     "all_member_bytes_rechecked": True,
                     "expanded_bytes": sum(map(len, files.values()))}
        native = {"archive_bytes": len(raw_archive), "archive_sha256": sha(raw_archive)}
        model = {"repository": "public/synthetic-community", "revision": "fixture",
                 "file": "fixture.gguf", "bytes": 1234, "sha256": sha(b"model identity only")}
        header = {"metadata_bytes": 3, "metadata_sha256": sha(b"hdr"),
                  "template": {"sha256": sha(b"prompt")}}
        calls = []
        def inspect(stream):
            calls.append(stream.read())
            self.assertEqual(calls[-1], raw_archive)
            return copy.deepcopy(inventory)
        helper = SimpleNamespace(MODEL=model, NATIVE=native, inspect_native=inspect,
            METADATA_BYTES=3, METADATA_SHA256=sha(b"hdr"), TEMPLATE_SHA256=sha(b"prompt"))
        metadata = {"schema": "resonance-translategemma-pinned-metadata/1",
            "status": "PASS_PUBLIC_METADATA_ONLY", "model": dict(model, full_sha256_verified=False),
            "model_execution": "NOT_RUN", "native_execution": "NOT_RUN",
            "full_weights_download": "NOT_RUN", "official_published_gguf": False, "metadata": header}
        old_native = {"schema": "resonance-gemma4-input-inspection/1",
            "status": "PASS_METADATA_ONLY", "native": native, "native_inventory": inventory,
            "model": {"scope": "Historical other-model metadata is not current-model authority"}}
        originals = {
            "model_metadata": ("model-metadata-observation.json", metadata),
            "native_archive_observation": ("native-input-observation.json", old_native)}
        origins, pins = {}, {}
        for key, (name, value) in originals.items():
            raw = subject.encoded(value)
            write(source, subject.PREFIX + name, raw)
            pins[subject.PREFIX + name] = git_blob(raw)
            origins[key] = dict(path=name, blob=git_blob(raw), **identity(raw))
        report = {"schema": "resonance-translategemma12-input-provenance/1",
                  "status": "PINNED_ORIGINAL_DATA_COMPOSITION", "model": model, "native": native,
                  "engine": subject.ENGINE, "protocol": subject.PROTOCOL, "revision": subject.MODEL,
                  "full_model_sha256_verified": False, "model_execution": "NOT_RUN",
                  "native_execution": "NOT_RUN", "combined_new_inspection_execution": "NOT_RUN",
                  "linguistic_quality": "NOT_REVIEWED", "model_header": header,
                  "native_inventory": inventory, "origins": origins}
        write(source, subject.PREFIX + "input-inspection.json", subject.encoded(report))
        args = SimpleNamespace(qualification_source=source, native_archive=archive)
        with patch.object(subject, "INSPECTION_SHA", sha(path.read_bytes())), \
                patch.object(subject, "SOURCE_PINS", pins):
            self.assertEqual(subject.original_inputs(args, helper), report)
        self.assertEqual(calls, [raw_archive])
        for field, value in (("full_model_sha256_verified", True), ("model_execution", "PASS"),
                             ("status", "PASS_NATIVE"), ("revision", "other"),
                             ("combined_new_inspection_execution", "PASS"),
                             ("linguistic_quality", "ACCEPTED")):
            changed = copy.deepcopy(report)
            changed[field] = value
            path.write_bytes(subject.encoded(changed))
            with self.subTest(field=field), patch.object(subject, "INSPECTION_SHA", sha(path.read_bytes())), \
                    patch.object(subject, "SOURCE_PINS", pins):
                with self.assertRaisesRegex(RuntimeError, "data-only admission scope"):
                    subject.original_inputs(args, helper)
        self.assertEqual(calls, [raw_archive])
        # Rebinding a synthetic original's own hash does not admit a different
        # community model, template, or a fabricated official-publication claim.
        for field in ("model", "template", "official"):
            changed = copy.deepcopy(metadata)
            if field == "model":
                changed["model"]["repository"] = "different/model"
            elif field == "template":
                changed["metadata"]["template"]["sha256"] = "0" * 64
            else:
                changed["official_published_gguf"] = True
            original_path = source / (subject.PREFIX + "model-metadata-observation.json")
            new_raw = subject.encoded(changed)
            original_path.write_bytes(new_raw)
            changed_report = copy.deepcopy(report)
            changed_report["origins"]["model_metadata"].update(
                blob=git_blob(new_raw), **identity(new_raw))
            changed_pins = dict(pins, **{subject.PREFIX + original_path.name: git_blob(new_raw)})
            path.write_bytes(subject.encoded(changed_report))
            with self.subTest(field=field), patch.object(subject, "INSPECTION_SHA", sha(path.read_bytes())), \
                    patch.object(subject, "SOURCE_PINS", changed_pins):
                with self.assertRaisesRegex(RuntimeError, "community model metadata authority"):
                    subject.original_inputs(args, helper)
        original_path.write_bytes(subject.encoded(metadata))
        path.write_bytes(subject.encoded(report))
        original_path.write_bytes(original_path.read_bytes() + b" ")
        with patch.object(subject, "INSPECTION_SHA", sha(path.read_bytes())), \
                patch.object(subject, "SOURCE_PINS", pins), self.assertRaises(RuntimeError):
            subject.original_inputs(args, helper)
        self.assertEqual(calls, [raw_archive])
        original_path.write_bytes(subject.encoded(metadata))
        def changed_after_inspection(stream):
            result = inspect(stream)
            archive.write_bytes(raw_archive + b"changed")
            return result
        helper.inspect_native = changed_after_inspection
        with patch.object(subject, "INSPECTION_SHA", sha(path.read_bytes())), \
                patch.object(subject, "SOURCE_PINS", pins):
            with self.assertRaisesRegex(RuntimeError, "archive changed"):
                subject.original_inputs(args, helper)
        self.assertEqual(len(calls), 2)

    def test_retained_tables_cover_all_four_core_providers_before_unknown_import_refusal(self):
        reports = {
            "llama-server.exe": image(imports=[imported("msvcp140.dll", names=["Run"])]),
            "msvcp140.dll": image(imports=[imported("msvcp140_1.dll", names=["Support"])],
                                  exports=[exported(1, "Run")]),
            "msvcp140_1.dll": image(imports=[imported("vcruntime140.dll", names=["Runtime"])],
                                    exports=[exported(1, "Support")]),
            "vcruntime140.dll": image(imports=[imported("vcruntime140_1.dll", names=["Frame"])],
                                      exports=[exported(1, "Runtime")]),
            "vcruntime140_1.dll": image(
                imports=[imported("not-admitted-system.dll", names=["UnresolvedFunction"])],
                exports=[exported(1, "Frame")])}
        root, parser, reads = self.closure(reports, folder="all-four-provider-refusal")
        path = self.root / "native-inspection.json"
        write(root, "host/not-admitted-system.dll", b"No host fallback")
        with self.assertRaisesRegex(RuntimeError, "not shipped or admitted"):
            subject.retained_native_closure(root, parser, path)
        report = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["error_type"], "RuntimeError")
        self.assertTrue(report["all_image_tables_complete"])
        self.assertEqual(report["images"], reports)
        self.assertEqual(report["requirements"], pe.requirement_map(reports))
        self.assertEqual(report["unshipped_dlls"], ["not-admitted-system.dll"])
        self.assertEqual(report["unadmitted_dlls"], ["not-admitted-system.dll"])
        self.assertEqual(report["active_requirement"],
            {"dll": "not-admitted-system.dll", "symbol": "UnresolvedFunction",
             "ordinal": False, "forwarder_depth": 0})
        self.assertEqual(report["native_execution"], "NOT_RUN")
        self.assertEqual(report["host_visual_studio"], "NOT_USED")
        self.assertEqual(len(reads), 5)
        self.assertEqual(report["image_files"],
            {name: subject.row(root / "native" / name) for name in reports})

    def test_retained_missing_name_ordinal_and_success_remain_distinct(self):
        for index, kind in enumerate(("name", "ordinal", "success")):
            reports = {
                "llama-server.exe": image(imports=[imported("bridge.dll", names=["Run"])]),
                "bridge.dll": image(exports=[exported(1, "Other")])}
            if kind == "ordinal":
                reports["llama-server.exe"]["imports"] = [imported("bridge.dll", ordinals=[7])]
            elif kind == "success":
                reports["bridge.dll"]["exports"] = [exported(1, "Run")]
            root, parser, reads = self.closure(reports, folder="retained-symbol-" + str(index))
            path = self.root / ("retained-symbol-" + str(index) + ".json")
            with self.subTest(kind=kind):
                if kind == "success":
                    result = subject.retained_native_closure(root, parser, path)
                    self.assertEqual(result["status"], "PASS_SHIPPED_SYMBOLS")
                else:
                    with self.assertRaisesRegex(RuntimeError, "lacks a required exported"):
                        subject.retained_native_closure(root, parser, path)
                report = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(report["images"], reports)
                self.assertEqual(report["requirements"], pe.requirement_map(reports))
                self.assertEqual(report["unshipped_dlls"], [])
                self.assertEqual(report["unadmitted_dlls"], [])
                self.assertEqual(len(reads), 2)
                if kind == "success":
                    self.assertEqual(report["status"], "PASS_SHIPPED_SYMBOLS")
                    self.assertIsNone(report["active_requirement"])
                    self.assertEqual(report["checked_shipped_symbols"], 1)
                else:
                    self.assertEqual(report["status"], "FAIL")
                    self.assertEqual(report["active_requirement"],
                        {"dll": "bridge.dll", "symbol": 7 if kind == "ordinal" else "Run",
                         "ordinal": kind == "ordinal", "forwarder_depth": 0})

    def test_retained_inspection_refuses_existing_output_and_oversized_json(self):
        root, parser, reads = self.closure({"llama-server.exe": image()},
                                          folder="bounded-retention")
        path = write(self.root, "existing-inspection.json", b"Keep exact original bytes")
        with self.assertRaisesRegex(RuntimeError, "must be new"):
            subject.retained_native_closure(root, parser, path)
        self.assertEqual(path.read_bytes(), b"Keep exact original bytes")
        self.assertEqual(reads, [])
        large = self.root / "bounded-inspection.json"
        with patch.object(subject, "MAX_JSON", 1), self.assertRaisesRegex(
                RuntimeError, "inspection exceeds its bound"):
            subject.retained_native_closure(root, parser, large)
        self.assertFalse(large.exists())
        self.assertEqual(len(reads), 1)



if __name__ == "__main__":
    unittest.main()
