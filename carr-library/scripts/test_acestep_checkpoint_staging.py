"""Synthetic file tests for the disposable ACE-Step qualification preparer."""
import hashlib
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from acestep_turbo_inference_qualification import checkpoint_code_assets, stage_reviewed_code

NAME = "acestep-v15-turbo/configuration_acestep_v15.py"
DATA = b"reviewed source only\n"
DIGEST = hashlib.sha256(DATA).hexdigest()


def asset(name):
    return SimpleNamespace(rfilename=name, blob_id="publisher-blob", size=10, lfs=None)


class CheckpointStaging(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.package = root / "pkg"
        self.checkpoints = root / "checkpoints"
        self.source = self.package / "acestep/models/turbo" / Path(NAME).name
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes(DATA)
        self.target = self.checkpoints / NAME
        self.expected = {NAME: DIGEST}

    def stage(self):
        return stage_reviewed_code(self.package, self.checkpoints, self.expected)

    def test_publisher_code_excluded(self):
        weight = asset("acestep-v15-turbo/model.safetensors")
        data, remote = checkpoint_code_assets([asset(NAME), weight], self.expected)
        self.assertEqual(data, [weight])
        self.assertEqual(remote[NAME]["blob_id"], "publisher-blob")
        self.assertEqual(self.stage(), self.expected)
        self.assertEqual(self.target.read_bytes(), DATA)

    def test_absent_publisher_code(self):
        self.assertEqual(checkpoint_code_assets([], self.expected), ([], {}))
        self.assertEqual(self.stage(), self.expected)

    def test_unknown_executables(self):
        for suffix in (".py", ".PY", ".pyc", ".pyo", ".so", ".dll", ".pyd"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                checkpoint_code_assets([asset("vae/unknown" + suffix)], self.expected)

    def test_duplicate_publisher_code(self):
        with self.assertRaises(ValueError):
            checkpoint_code_assets([asset(NAME), asset(NAME)], self.expected)

    def test_bad_source_hash(self):
        self.source.write_bytes(b"wrong")
        with self.assertRaises(ValueError):
            self.stage()
        self.assertFalse(self.target.exists())

    def test_no_overwrite(self):
        self.target.parent.mkdir(parents=True)
        self.target.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            self.stage()
        self.assertEqual(self.target.read_bytes(), b"existing")

    def test_source_symlink(self):
        original = self.source.with_suffix(".original")
        self.source.rename(original)
        self.source.symlink_to(original)
        with self.assertRaises(ValueError):
            self.stage()

    def test_source_hardlink(self):
        self.source.with_suffix(".alias").hardlink_to(self.source)
        with self.assertRaises(ValueError):
            self.stage()


if __name__ == "__main__":
    unittest.main(verbosity=2)
