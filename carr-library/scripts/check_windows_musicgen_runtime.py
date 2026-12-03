"""Archive admission regressions for the native MusicGen build-only helper."""
import importlib.util
import io
from pathlib import Path
import tarfile
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().with_name("prepare_windows_musicgen_runtime.py")
SPEC = importlib.util.spec_from_file_location("prepare_windows_musicgen_runtime", SCRIPT)
build = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build)


class VendorArchiveAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.archive = self.root / "candidate.tar.gz"
        self.destination = self.root / "extracted"

    def pack(self, members):
        with tarfile.open(self.archive, "w:gz") as archive:
            for name, kind, payload in members:
                entry = tarfile.TarInfo(name)
                entry.type = kind
                if kind == tarfile.REGTYPE:
                    entry.size = len(payload)
                    archive.addfile(entry, io.BytesIO(payload))
                else:
                    entry.linkname = payload
                    archive.addfile(entry)

    def test_regular_members_preserve_exact_bytes(self):
        self.pack([("bin/example.dll", tarfile.REGTYPE, b"controlled native-byte fixture"),
                   ("include/example.h", tarfile.REGTYPE, b"controlled header")])
        build.extract_regular_tar(self.archive, self.destination, maximum_bytes=1024)
        self.assertEqual((self.destination / "bin/example.dll").read_bytes(),
                         b"controlled native-byte fixture")
        self.assertEqual((self.destination / "include/example.h").read_bytes(), b"controlled header")

    def test_escape_paths_are_refused_before_creating_output(self):
        for name in ("../outside", "/absolute", "C:/drive", "bin\\outside"):
            with self.subTest(name=name):
                self.pack([(name, tarfile.REGTYPE, b"untrusted")])
                with self.assertRaises(ValueError):
                    build.extract_regular_tar(self.archive, self.destination, maximum_bytes=1024)
                self.assertFalse(self.destination.exists())

    def test_archive_links_are_refused_before_creating_output(self):
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
            with self.subTest(kind=kind):
                self.pack([("bin/library.dll", kind, "../external")])
                with self.assertRaises(ValueError):
                    build.extract_regular_tar(self.archive, self.destination, maximum_bytes=1024)
                self.assertFalse(self.destination.exists())

    def test_case_collisions_and_expansion_budget_are_refused(self):
        self.pack([("bin/Library.dll", tarfile.REGTYPE, b"one"),
                   ("BIN/library.DLL", tarfile.REGTYPE, b"two")])
        with self.assertRaises(ValueError):
            build.extract_regular_tar(self.archive, self.destination, maximum_bytes=1024)
        self.assertFalse(self.destination.exists())
        self.pack([("large.bin", tarfile.REGTYPE, b"0123456789")])
        with self.assertRaises(ValueError):
            build.extract_regular_tar(self.archive, self.destination, maximum_bytes=9)
        self.assertFalse(self.destination.exists())


if __name__ == "__main__":
    unittest.main()
