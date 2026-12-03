"""Exercise the inference wheel against real isolated Git objects and archives."""
from __future__ import annotations

import base64
import csv
from email.parser import BytesParser
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile


SCRIPT = Path(__file__).with_name("repack_audiocraft_inference.py")
specification = importlib.util.spec_from_file_location("inference_wheel_fixture", SCRIPT)
profile = importlib.util.module_from_spec(specification)
specification.loader.exec_module(profile)


class InferenceWheelTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / "upstream"
        self.source.mkdir()
        self.environment = dict(os.environ)
        self.environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                                GIT_TERMINAL_PROMPT="0")
        self.git("init", "--object-format=sha1", "--template=")
        self.package = {
            "audiocraft/__init__.py": b'__version__ = "1.4.0a2"\n',
            "audiocraft/models/__init__.py": b"",
            "audiocraft/models/musicgen.py": b"# exact inference source fixture\n",
            "audiocraft/py.typed": b"",
        }
        for name, data in self.package.items():
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        (self.source / "LICENSE").write_bytes(b"MIT source fixture: retain this complete notice.\n")
        self.requirements = b"# pinned fixture\nav==11.0.0\ntorch==2.1.0\npesq\nnumpy<2.0.0 # retained\n"
        (self.source / "requirements.txt").write_bytes(self.requirements)
        (self.source / "setup.py").write_text("raise RuntimeError('setup must never execute')\n", encoding="utf-8")
        self.revision = self.commit()
        self.output = self.root / "wheel" / profile.WHEEL_FILENAME
        self.output.parent.mkdir()

    def git(self, *arguments, input=None):
        result = subprocess.run(["git", "-C", str(self.source), *arguments], input=input,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=self.environment, timeout=15, check=True)
        return result.stdout.strip()

    def commit(self, add=True):
        if add:
            self.git("add", "--all")
        self.git("-c", "user.name=Inference fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "--no-verify", "-m", "fixture")
        return self.git("rev-parse", "HEAD").decode("ascii")

    def build(self, output=None, revision=None):
        with patch.object(profile, "UPSTREAM_REVISION", revision or self.revision):
            return profile.build_wheel(self.source, output or self.output)

    def test_real_wheel_preserves_source_license_requirements_and_complete_record(self):
        report = self.build()
        self.assertEqual(report["actual_inference"], "NOT_RUN")
        self.assertEqual(report["package_files"], 4)
        self.assertEqual(report["sha256"], hashlib.sha256(self.output.read_bytes()).hexdigest())
        with zipfile.ZipFile(self.output) as wheel:
            self.assertIsNone(wheel.testzip())
            for name, data in self.package.items():
                self.assertEqual(wheel.read(name), data)
            metadata = BytesParser().parsebytes(wheel.read(profile.DIST_INFO + "/METADATA"))
            self.assertEqual(metadata["Name"], "carr-audiocraft-inference")
            self.assertEqual(metadata["Version"], profile.DISTRIBUTION_VERSION)
            self.assertEqual(metadata.get_all("Requires-Dist"), ["av==11.0.0", "torch==2.1.0", "numpy<2.0.0"])
            provenance = json.loads(wheel.read(profile.DIST_INFO + "/" + profile.PROFILE_FILENAME))
            self.assertEqual(provenance["source_revision"], self.revision)
            self.assertEqual(provenance["source_package_tree"], self.git("rev-parse", "HEAD:audiocraft").decode())
            self.assertEqual(provenance["original_requirements"], self.requirements.decode())
            self.assertEqual(provenance["omitted_requirements"], ["pesq"])
            self.assertEqual(wheel.read(provenance["license"]["wheel_path"]), (self.source / "LICENSE").read_bytes())
            for name, data in self.package.items():
                self.assertEqual(provenance["package_files"][name], hashlib.sha256(data).hexdigest())
                self.assertEqual(provenance["package_git_blobs"][name], self.git("rev-parse", "HEAD:" + name).decode())
            record_name = profile.DIST_INFO + "/RECORD"
            records = list(csv.reader(io.StringIO(wheel.read(record_name).decode())))
            self.assertEqual({row[0] for row in records}, set(wheel.namelist()))
            self.assertEqual(len(records), len(wheel.namelist()))
            for name, digest, size in records:
                if name == record_name:
                    self.assertEqual((digest, size), ("", ""))
                else:
                    data = wheel.read(name)
                    expected = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
                    self.assertEqual(digest, "sha256=" + expected)
                    self.assertEqual(int(size), len(data))

    def test_committed_bytes_ignore_dirty_checkout_and_are_deterministic(self):
        first = self.build()
        (self.source / "audiocraft/models/musicgen.py").write_bytes(b"unreviewed local replacement\n")
        (self.source / "audiocraft/untracked.py").write_bytes(b"untracked\n")
        second_path = self.root / "second" / profile.WHEEL_FILENAME
        second_path.parent.mkdir()
        second = self.build(second_path)
        self.assertEqual(first["sha256"], second["sha256"])
        self.assertEqual(self.output.read_bytes(), second_path.read_bytes())

    def test_wrong_revision_is_rejected_before_wheel_creation(self):
        with self.assertRaisesRegex(ValueError, "exact reviewed AudioCraft revision"):
            self.build(revision="0" * 40)
        self.assertFalse(self.output.exists())

    def test_changed_package_version_is_rejected(self):
        (self.source / "audiocraft/__init__.py").write_bytes(b'__version__ = "2.0.0"\n')
        self.revision = self.commit()
        with self.assertRaisesRegex(ValueError, "package version changed"):
            self.build()
        self.assertFalse(self.output.exists())

    def test_missing_or_duplicate_pesq_is_not_silently_rewritten(self):
        for text in (b"torch==2.1.0\n", b"torch==2.1.0\npesq\npesq\n", b"torch==2.1.0\npesq>=0.0.4\n"):
            with self.subTest(requirements=text):
                (self.source / "requirements.txt").write_bytes(text)
                self.revision = self.commit()
                with self.assertRaisesRegex(ValueError, "exactly one literal PESQ"):
                    self.build()
                self.assertFalse(self.output.exists())

    def test_package_symlink_git_object_is_rejected_without_following_it(self):
        identity = self.git("hash-object", "-w", "--stdin", input=b"../../private-file").decode()
        self.git("update-index", "--add", "--cacheinfo", "120000", identity, "audiocraft/external.py")
        self.revision = self.commit(add=False)
        with self.assertRaisesRegex(ValueError, "unique regular source files"):
            self.build()
        self.assertFalse(self.output.exists())

    def test_windows_case_collision_is_rejected_from_git_index(self):
        identity = self.git("rev-parse", "HEAD:audiocraft/models/musicgen.py").decode()
        self.git("update-index", "--add", "--cacheinfo", "100644", identity, "audiocraft/models/MUSICGEN.py")
        self.revision = self.commit(add=False)
        with self.assertRaisesRegex(ValueError, "unique regular source files"):
            self.build()
        self.assertFalse(self.output.exists())

    def test_windows_reserved_filename_is_rejected_from_git_objects(self):
        identity = self.git("rev-parse", "HEAD:audiocraft/models/musicgen.py")
        # Windows Git rejects CON.py in its index before our validator runs.
        # Construct only real Git objects; never create or check out that path.
        package = self.git("ls-tree", "-z", "HEAD:audiocraft")
        package += b"100644 blob " + identity + b"\tCON.py\0"
        package_tree = self.git("mktree", "-z", input=package)
        roots = []
        for entry in self.git("ls-tree", "-z", "HEAD").split(b"\0"):
            if not entry:
                continue
            metadata, name = entry.split(b"\t", 1)
            if name == b"audiocraft":
                entry = b"040000 tree " + package_tree + b"\taudiocraft"
            roots.append(entry + b"\0")
        tree = self.git("mktree", "-z", input=b"".join(roots)).decode("ascii")
        self.revision = self.git("-c", "user.name=Inference fixture",
            "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false",
            "commit-tree", tree, "-p", "HEAD", "-m", "reserved path object fixture").decode("ascii")
        self.git("update-ref", "HEAD", self.revision)
        self.assertEqual(self.git("rev-parse", "HEAD:audiocraft/CON.py"), identity)
        self.assertEqual(
            {path.relative_to(self.source).as_posix(): path.read_bytes()
             for path in (self.source / "audiocraft").rglob("*") if path.is_file()},
            self.package)
        with self.assertRaisesRegex(ValueError, "nonportable archive path"):
            self.build()
        self.assertFalse(self.output.exists())

    def test_existing_output_is_preserved(self):
        self.output.write_bytes(b"keep existing user file\n")
        with self.assertRaises(FileExistsError):
            self.build()
        self.assertEqual(self.output.read_bytes(), b"keep existing user file\n")

    def test_git_replacement_does_not_replace_committed_package_bytes(self):
        old = self.git("rev-parse", "HEAD:audiocraft/models/musicgen.py").decode()
        replacement = self.git("hash-object", "-w", "--stdin", input=b"replaced source bytes\n").decode()
        self.git("replace", old, replacement)
        self.assertEqual(self.git("cat-file", "blob", old), b"replaced source bytes")
        self.build()
        with zipfile.ZipFile(self.output) as wheel:
            self.assertEqual(wheel.read("audiocraft/models/musicgen.py"), self.package["audiocraft/models/musicgen.py"])

    def test_promisor_remote_is_rejected_without_fetching(self):
        self.git("config", "remote.fixture.promisor", "true")
        self.git("config", "remote.fixture.url", "https://example.invalid/no-network")
        with self.assertRaisesRegex(ValueError, "Promisor remotes"):
            self.build()
        self.assertFalse(self.output.exists())

    def test_partial_archive_failure_removes_only_its_own_new_output(self):
        with patch.object(profile, "_member", side_effect=OSError("simulated write failure")):
            with self.assertRaisesRegex(OSError, "simulated write failure"):
                self.build()
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
