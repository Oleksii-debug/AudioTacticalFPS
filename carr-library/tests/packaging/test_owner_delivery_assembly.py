"""The pinned Windows compiler is extracted without shell module resolution."""
from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import stat
import tempfile
import unittest
import warnings
import zipfile


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "tested_owner_delivery_assembly", ROOT / "packaging/assemble_owner_delivery.py"
)
ASSEMBLY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ASSEMBLY)


class OwnerCompilerExtractionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.archive = self.root / "compiler.zip"
        self.target = self.root / "Компілятор з пробілами"

    def make_archive(self, entries):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(self.archive, "w") as packed:
                for name, content in entries:
                    if isinstance(name, str):
                        # ZipInfo normalizes backslashes on Windows and
                        # truncates NULs. Write the requested raw hostile
                        # member in both ZIP headers, on every platform.
                        entry = zipfile.ZipInfo(name)
                        entry.filename = name
                        entry.orig_filename = name
                    else:
                        entry = name
                    packed.writestr(entry, content)
        raw = self.archive.read_bytes()
        return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

    def test_complete_pinned_compiler_and_headers_are_extracted(self):
        files = {"zig-0.14.1/zig.exe": b"MZ\x00fixture",
                 "zig-0.14.1/lib/include/windows.h": b"header fixture\n"}
        lock = self.make_archive([("zig-0.14.1/", b""), *files.items()])
        ASSEMBLY.extract_toolchain(self.archive, self.target, lock)
        self.assertEqual({p.relative_to(self.target).as_posix(): p.read_bytes()
                          for p in self.target.rglob("*") if p.is_file()}, files)

    def test_wrong_size_creates_no_output(self):
        lock = self.make_archive([("zig/zig.exe", b"fixture")])
        lock["bytes"] += 1
        with self.assertRaisesRegex(ValueError, "pinned identity"):
            ASSEMBLY.extract_toolchain(self.archive, self.target, lock)
        self.assertFalse(self.target.exists())

    def test_wrong_digest_creates_no_output(self):
        lock = self.make_archive([("zig/zig.exe", b"fixture")])
        lock["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "pinned identity"):
            ASSEMBLY.extract_toolchain(self.archive, self.target, lock)
        self.assertFalse(self.target.exists())

    def test_existing_output_is_preserved(self):
        lock = self.make_archive([("zig/zig.exe", b"fixture")])
        self.target.mkdir()
        marker = self.target / "keep"
        marker.write_bytes(b"unchanged")
        with self.assertRaises(FileExistsError):
            ASSEMBLY.extract_toolchain(self.archive, self.target, lock)
        self.assertEqual(marker.read_bytes(), b"unchanged")
        self.assertEqual(list(self.target.iterdir()), [marker])

    def test_unsafe_names_are_rejected_before_any_file_is_written(self):
        for number, name in enumerate((
                "../outside", "/absolute", "C:/drive", "zig/../outside",
                "zig\\escape", "zig/\x00hidden", "zig//alias", "zig/./alias", "zig/trailing.")):
            with self.subTest(name=name):
                target = self.target.with_name(self.target.name + "-" + str(number))
                lock = self.make_archive([("zig/ordinary", b"first"), (name, b"rejected")])
                with zipfile.ZipFile(self.archive) as packed:
                    self.assertEqual(packed.infolist()[1].orig_filename, name)
                with self.assertRaisesRegex(ValueError, "unsafe or ambiguous"):
                    ASSEMBLY.extract_toolchain(self.archive, target, lock)
                self.assertFalse(target.exists())
        self.assertFalse((self.root / "outside").exists())

    def test_duplicate_and_windows_case_aliases_are_rejected(self):
        for number, second in enumerate(("zig/zig.exe", "ZIG/ZIG.EXE")):
            with self.subTest(second=second):
                target = self.target.with_name(self.target.name + "-" + str(number))
                lock = self.make_archive([("zig/zig.exe", b"first"), (second, b"second")])
                with self.assertRaisesRegex(ValueError, "unsafe or ambiguous"):
                    ASSEMBLY.extract_toolchain(self.archive, target, lock)
                self.assertFalse(target.exists())

    def test_archive_link_is_rejected(self):
        link = zipfile.ZipInfo("zig/link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        lock = self.make_archive([(link, b"../../outside")])
        with self.assertRaisesRegex(ValueError, "unsafe or ambiguous"):
            ASSEMBLY.extract_toolchain(self.archive, self.target, lock)
        self.assertFalse(self.target.exists())


if __name__ == "__main__":
    unittest.main()
