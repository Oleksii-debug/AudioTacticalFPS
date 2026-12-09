"""Portable SDK admission regressions; these do not run a native compiler."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import tarfile
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).with_name("build_ffmpeg6_msvc_sdk.py")
SPEC = importlib.util.spec_from_file_location("ffmpeg6_sdk_check", SCRIPT)
sdk = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sdk)
CONFIGURE = '\n'.join(name + '="' + body + '"' for name, body in (
    ("EXTERNAL_LIBRARY_GPL_LIST", "libx264"),
    ("EXTERNAL_LIBRARY_LIST", "$EXTERNAL_LIBRARY_GPL_LIST libopus"),
    ("EXTERNAL_AUTODETECT_LIBRARY_LIST", "zlib iconv"),
    ("HWACCEL_LIBRARY_LIST", "opencl"),
    ("HWACCEL_AUTODETECT_LIBRARY_LIST", "cuda")))


def configuration():
    values = {"CONFIG_" + name.upper(): 1 for name in sdk.LIBRARIES}
    values.update(CONFIG_SHARED=1, CONFIG_STATIC=0, CONFIG_GPL=0,
        CONFIG_NONFREE=0, CONFIG_VERSION3=0, CONFIG_NETWORK=0,
        CONFIG_POSTPROC=0, CONFIG_FFMPEG=0, CONFIG_FFPROBE=0, CONFIG_FFPLAY=0,
        CONFIG_DOC=0, CONFIG_AUTODETECT=0, HAVE_X86ASM=0, HAVE_INLINE_ASM=0,
        ARCH_X86=0, ARCH_X86_32=0, ARCH_X86_64=0)
    values.update({"CONFIG_" + name.upper(): 0 for name in sdk.external_names(CONFIGURE)})
    return "\n".join(f"#define {key} {value}" for key, value in values.items()) + "\n"


def pe():
    value = bytearray(512)
    value[:2] = b"MZ"
    struct.pack_into("<I", value, 60, 128)
    value[128:132] = b"PE\0\0"
    struct.pack_into("<H", value, 132, 0x8664)
    struct.pack_into("<H", value, 150, 0x2000)
    struct.pack_into("<H", value, 152, 0x20B)
    return bytes(value)


class CoreSdkTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()

    def tar(self, rows):
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w") as archive:
            for name, kind in rows:
                entry = tarfile.TarInfo(name)
                entry.type = kind
                if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
                    entry.linkname = "outside"
                archive.addfile(entry, io.BytesIO())
        stream.seek(0)
        return tarfile.open(fileobj=stream, mode="r:")

    def test_safe_archive_inventory_preserves_explicit_parent(self):
        with self.tar((("ffmpeg-6.0", tarfile.DIRTYPE),
                       ("ffmpeg-6.0/libavcodec/a.c", tarfile.REGTYPE),
                       ("ffmpeg-6.0/libavcodec", tarfile.DIRTYPE))) as archive:
            members, size = sdk.archive_members(archive)
        self.assertEqual(len(members), 3)
        self.assertEqual(size, 0)

    def test_archive_aliases_traversal_specials_and_parent_collisions_refused(self):
        groups = [(("ffmpeg-6.0/" + name, tarfile.REGTYPE),) for name in (
            "../escape", "a/../../escape", "NUL.txt", "a:stream", "a.", "a\\b", "a//b")]
        groups += [(("ffmpeg-6.0/link", kind),) for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE)]
        groups += [(("ffmpeg-6.0/A", tarfile.REGTYPE), ("ffmpeg-6.0/a", tarfile.REGTYPE)),
                   (("ffmpeg-6.0/a/b", tarfile.REGTYPE), ("ffmpeg-6.0/a", tarfile.REGTYPE)),
                   (("wrong/a", tarfile.REGTYPE),)]
        for rows in groups:
            with self.subTest(rows=rows), self.tar(rows) as archive, self.assertRaises(ValueError):
                sdk.archive_members(archive)

    def test_bad_release_hash_never_creates_extraction_directory(self):
        source = self.root / "fake.tar.xz"
        source.write_bytes(b"not the release")
        target = self.root / "unpublished"
        with self.assertRaises(ValueError):
            sdk.inspect_source(source, extract_to=target)
        self.assertFalse(target.exists())

    def test_config_accepts_core_only_but_rejects_actual_gpl_external_or_network(self):
        good = configuration()
        sdk.validate_configuration(good, "CC=cl.exe\n", CONFIGURE)
        sdk.validate_configuration(good + "#define CONFIG_LIBX264 0\n", "CC=cl.exe\n", CONFIGURE)
        with self.assertRaises(ValueError):
            sdk.validate_configuration(good + "#define CONFIG_LIBX264 1\n", "CC=cl.exe\n", CONFIGURE)
        for key in ("CONFIG_GPL", "CONFIG_VERSION3", "CONFIG_NONFREE", "CONFIG_NETWORK",
                    "CONFIG_LIBX264", "CONFIG_CUDA", "CONFIG_ZLIB", "HAVE_X86ASM",
                    "ARCH_X86", "ARCH_X86_32", "ARCH_X86_64"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                sdk.validate_configuration(good.replace(f"{key} 0", f"{key} 1"), "CC=cl.exe\n", CONFIGURE)
        with self.assertRaises(ValueError):
            sdk.validate_configuration(good, "CC=gcc\n", CONFIGURE)

    def test_dumpbin_rejects_mingw_dynamic_crt_unknown_and_truncated_output(self):
        def raw(name):
            return "Image has the following dependencies:\n\n    " + name + "\n\n  Summary\n 1000 .text\n"
        self.assertEqual(sdk.dependent_dlls(raw("KERNEL32.dll")), ["kernel32.dll"])
        for name in ("libgcc_s_seh-1.dll", "libwinpthread-1.dll", "VCRUNTIME140.dll",
                     "unreviewed.dll", "KERNEL32.dll\n  delayed imports"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                sdk.dependent_dlls(raw(name))
        with self.assertRaises(ValueError):
            sdk.dependent_dlls(raw("KERNEL32.dll").split("Summary")[0])

    def test_real_pe_header_shape_requires_x64_dll_and_pe32_plus(self):
        path = self.root / "native.dll"
        path.write_bytes(pe())
        sdk.pe_x64(path)
        for offset, value in ((132, 0x14C), (150, 0), (152, 0x10B)):
            changed = bytearray(pe())
            struct.pack_into("<H", changed, offset, value)
            path.write_bytes(changed)
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                sdk.pe_x64(path)

    def test_inventory_refuses_links_and_detects_bytes_added_after_sealing(self):
        path = self.root / "one"
        path.write_bytes(b"owned")
        original = sdk.inventory(self.root)
        path.write_bytes(b"other")
        self.assertNotEqual(sdk.inventory(self.root), original)
        alias = self.root / "alias"
        os.link(path, alias)  # Ordinary NTFS hardlink; no Windows symlink privilege needed.
        with self.assertRaises(ValueError):
            sdk.inventory(self.root)

    def make_sdk(self):
        """Synthetic PE metadata only; no executable bytes are loaded."""
        root = self.root / "sdk"
        for name in ("bin", "lib", "source", "notices", "provenance", "include"):
            (root / name).mkdir(parents=True)
        lock = sdk.source_lock()
        fake_lock = dict(lock, pinned_files={})
        for name in sdk.NOTICES:
            data = ("Synthetic original " + name).encode()
            (root / "notices" / name).write_bytes(data)
            fake_lock["pinned_files"][name] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        (root / "source/ffmpeg-6.0.tar.xz").write_bytes(b"synthetic source fixture only")
        (root / "provenance/config.h").write_text(configuration(), encoding="utf-8", newline="\n")
        (root / "provenance/config.mak").write_text("CC=cl.exe\n", encoding="utf-8", newline="\n")
        sdk.write_json(root / "provenance/source-lock.json", fake_lock)
        rows = {}
        config = " ".join(["--prefix=/owned/sdk", *sdk.CONFIGURE_FLAGS])
        for name, major in sdk.LIBRARIES.items():
            dll = root / "bin" / f"{name}-{major}.dll"
            dll.write_bytes(pe())
            (root / "lib" / f"{name}.lib").write_bytes(b"synthetic import library")
            headers = root / "include" / ("lib" + name)
            headers.mkdir()
            (headers / "version.h").write_text("/* fixture */\n")
            raw = "Image has the following dependencies:\n KERNEL32.dll\n Summary\n"
            (root / "provenance" / f"{name}-dependencies.txt").write_text(raw)
            rows[name] = {"version": major << 16, "license": sdk.LICENSE,
                "configuration": config, "dependencies": ["kernel32.dll"], "sha256": sdk.digest(dll)}
        report = {"schema": sdk.SCHEMA,
            "source": {key: fake_lock[key] for key in ("version", "url", "size", "sha256", "git_commit")},
            "builder": {"source_commit": "a" * 40, "source_tree": "b" * 40,
                "script_sha256": sdk.digest(SCRIPT.resolve()), "tools": {"fixture": True},
                "cpu_count": 2, "commands": [{"fixture": True}]},
            "configure": {"flags": list(sdk.CONFIGURE_FLAGS), "prefix": "/owned/sdk"},
            "libraries": rows, "inventory": sdk.inventory(root), "qualification": dict(sdk.QUALIFICATION)}
        sdk.write_json(root / sdk.MANIFEST, report)
        self.addCleanup(patch.stopall)
        patch.object(sdk, "source_lock", return_value=fake_lock).start()
        patch.object(sdk, "inspect_source", return_value=CONFIGURE).start()
        return root, report

    def test_complete_consumer_receipt_readback_and_selected_digest(self):
        root, report = self.make_sdk()
        self.assertEqual(sdk.verify_sdk(root, expected_manifest_sha256=sdk.digest(root / sdk.MANIFEST)), (root, report))
        with self.assertRaises(ValueError):
            sdk.verify_sdk(root, expected_manifest_sha256="0" * 64)

    def test_plain_c_architecture_flags_do_not_admit_a_resealed_x86_sdk(self):
        # n6.0 configure line 7364 disables ARCH_LIST for --disable-asm.
        # This checks the complete consumer boundary, not just a mirrored flag.
        self.assertIn("--disable-asm", sdk.CONFIGURE_FLAGS)
        self.assertIn("--arch=x86_64", sdk.CONFIGURE_FLAGS)
        root, report = self.make_sdk()
        config = (root / "provenance/config.h").read_text(encoding="utf-8")
        for name in ("ARCH_X86", "ARCH_X86_32", "ARCH_X86_64"):
            self.assertIn(f"#define {name} 0\n", config)
        self.assertEqual(sdk.verify_sdk(root), (root, report))

        # Reseal both the full inventory and the per-library digest so rejection
        # must still come from the actual x64 DLL shape, not stale file hashes.
        dll = root / "bin/avcodec-60.dll"
        changed = bytearray(dll.read_bytes())
        struct.pack_into("<H", changed, 132, 0x14C)
        struct.pack_into("<H", changed, 152, 0x10B)
        dll.write_bytes(changed)
        report["libraries"]["avcodec"]["sha256"] = sdk.digest(dll)
        report["inventory"] = sdk.inventory(root)
        (root / sdk.MANIFEST).write_text(json.dumps(report), encoding="utf-8", newline="\n")
        with self.assertRaisesRegex(ValueError, r"native x64 PE32\+ DLLs"):
            sdk.verify_sdk(root)

    def test_changed_and_extra_payload_refused_before_consumer_use(self):
        root, report = self.make_sdk()
        dll = root / "bin/avcodec-60.dll"
        original = dll.read_bytes()
        dll.write_bytes(original + b"changed")
        with self.assertRaises(ValueError):
            sdk.verify_sdk(root)
        dll.write_bytes(original)
        (root / "extra.dll").write_bytes(b"unlisted")
        with self.assertRaises(ValueError):
            sdk.verify_sdk(root)

    def test_resealed_extra_bin_and_missing_core_library_still_refused(self):
        root, report = self.make_sdk()
        extra = root / "bin/foreign.dll"
        extra.write_bytes(pe())
        report["inventory"] = sdk.inventory(root)
        (root / sdk.MANIFEST).write_text(json.dumps(report))
        with self.assertRaises(ValueError):
            sdk.verify_sdk(root)
        extra.unlink()
        (root / "lib/avformat.lib").unlink()
        report["inventory"] = sdk.inventory(root)
        (root / sdk.MANIFEST).write_text(json.dumps(report))
        with self.assertRaises(ValueError):
            sdk.verify_sdk(root)

    def test_resealed_config_and_false_inference_claim_not_accepted(self):
        root, report = self.make_sdk()
        config = root / "provenance/config.h"
        original = config.read_text()
        config.write_text(original.replace("CONFIG_GPL 0", "CONFIG_GPL 1"), encoding="utf-8", newline="\n")
        report["inventory"] = sdk.inventory(root)
        (root / sdk.MANIFEST).write_text(json.dumps(report))
        with self.assertRaises(ValueError):
            sdk.verify_sdk(root)
        config.write_text(original, encoding="utf-8", newline="\n")
        report["inventory"] = sdk.inventory(root)
        report["qualification"]["musicgen"] = "PASS"
        (root / sdk.MANIFEST).write_text(json.dumps(report))
        with self.assertRaises(ValueError):
            sdk.verify_sdk(root)

    def test_json_duplicate_keys_are_not_a_valid_receipt(self):
        path = self.root / "receipt.json"
        path.write_text('{"schema":"old","schema":"new"}')
        with self.assertRaises(ValueError):
            sdk.read_json(path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
