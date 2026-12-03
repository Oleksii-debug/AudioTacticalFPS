"""Source-only admission checks for the pinned Actions container; no network."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import stat
import tempfile
import unittest
import urllib.request
import warnings
import zipfile


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


parser = argparse.ArgumentParser()
parser.add_argument("--checkout", type=Path, required=True)
args, remaining = parser.parse_known_args()
HERE = Path(__file__).resolve().parent
QUALIFY = load(HERE / "qualify.py", "_artifact_qualification")
DELIVERY = load(args.checkout / "packaging/create_delivery.py", "_artifact_original_delivery")
RECORD = QUALIFY.inputs(HERE / "owner-inputs.json")
NAMES = list(RECORD["artifact_members"])


class NonSeekable(io.BytesIO):
    def seekable(self):
        return False

    def seek(self, *args, **kwargs):
        raise io.UnsupportedOperation("streamed Actions ZIP")


class ArtifactAdmission(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.archive = self.root / "artifact.zip"
        self.destination = self.root / "retained"
        self.payloads = {name: (name + "\n").encode("utf-8") for name in NAMES}

    def write(self, *, names=None, mode=zipfile.ZIP_STORED, streamed=False, linked=None, data=None):
        output = NonSeekable() if streamed else io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(output, "w", compression=mode) as packed:
                for name in (NAMES if names is None else names):
                    row = zipfile.ZipInfo(name)
                    row.create_system = 3
                    row.external_attr = ((stat.S_IFLNK if name == linked else stat.S_IFREG) | 0o644) << 16
                    row.compress_type = mode
                    packed.writestr(row, (data or self.payloads).get(name, b"unexpected"))
        raw = output.getvalue()
        self.archive.write_bytes(raw)
        facts = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        members = {name: {"bytes": len(value), "sha256": hashlib.sha256(value).hexdigest()}
                   for name, value in self.payloads.items()}
        return facts, members

    def admit(self, facts, members):
        return QUALIFY.unpack_artifact(self.archive, self.destination, facts, members, DELIVERY)

    def test_exact_stored_four_members_preserve_bytes(self):
        facts, members = self.write()
        result = self.admit(facts, members)
        self.assertEqual(set(result), set(NAMES))
        self.assertEqual({name: path.read_bytes() for name, path in result.items()}, self.payloads)

    def test_streamed_deflate_actions_wrapper_accepts_descriptors(self):
        facts, members = self.write(mode=zipfile.ZIP_DEFLATED, streamed=True)
        with zipfile.ZipFile(self.archive) as packed:
            self.assertTrue(all(row.flag_bits & 8 for row in packed.infolist()))
        self.assertEqual({name: path.read_bytes() for name, path in self.admit(facts, members).items()},
                         self.payloads)

    def test_outer_digest_mismatch_refuses_before_any_extraction(self):
        facts, members = self.write()
        facts["sha256"] = "0" * 64
        with self.assertRaisesRegex(RuntimeError, "artifact bytes differ"):
            self.admit(facts, members)
        self.assertFalse(self.destination.exists())

    def test_extra_member_refuses_before_any_extraction(self):
        facts, members = self.write(names=NAMES + ["extra.exe"])
        with self.assertRaisesRegex(RuntimeError, "artifact directory"):
            self.admit(facts, members)
        self.assertFalse(self.destination.exists())

    def test_duplicate_member_refuses_before_any_extraction(self):
        facts, members = self.write(names=NAMES[:-1] + [NAMES[0]])
        with self.assertRaisesRegex(RuntimeError, "member inventory"):
            self.admit(facts, members)
        self.assertFalse(self.destination.exists())

    def test_traversal_member_refuses_without_outside_write(self):
        facts, members = self.write(names=NAMES[:-1] + ["../escape"])
        with self.assertRaisesRegex(RuntimeError, "member inventory"):
            self.admit(facts, members)
        self.assertFalse((self.root / "escape").exists())
        self.assertFalse(self.destination.exists())

    def test_linked_member_refuses_before_any_extraction(self):
        facts, members = self.write(linked=NAMES[0])
        with self.assertRaisesRegex(RuntimeError, "linked, encrypted"):
            self.admit(facts, members)
        self.assertFalse(self.destination.exists())

    def test_exact_outer_hash_cannot_admit_resized_member(self):
        changed = dict(self.payloads)
        changed[NAMES[0]] += b"X"
        facts, members = self.write(data=changed)
        with self.assertRaisesRegex(RuntimeError, "resized artifact member"):
            self.admit(facts, members)
        self.assertFalse(self.destination.exists())

    def test_exact_outer_hash_cannot_admit_same_size_changed_member(self):
        changed = dict(self.payloads)
        changed[NAMES[0]] = b"X" + changed[NAMES[0]][1:]
        facts, members = self.write(data=changed)
        with self.assertRaisesRegex(RuntimeError, "member checksum"):
            self.admit(facts, members)

    def test_existing_destination_is_preserved(self):
        facts, members = self.write()
        self.destination.mkdir()
        marker = self.destination / "owner.txt"
        marker.write_bytes(b"foreign")
        with self.assertRaisesRegex(RuntimeError, "fresh destination"):
            self.admit(facts, members)
        self.assertEqual(marker.read_bytes(), b"foreign")
        self.assertEqual(list(self.destination.iterdir()), [marker])

    def test_readonly_token_removed_from_observed_actions_redirect(self):
        request = urllib.request.Request(
            "https://api.github.com/repos/Oleksii-debug/AudioTacticalFPS/actions/artifacts/15747766886/zip",
            headers={"Authorization": "Bearer synthetic-token", "Accept": "application/octet-stream"})
        redirected = QUALIFY.AssetRedirect().redirect_request(
            request, None, 302, "Found", {}, "https://productionresultssa0.blob.core.windows.net/artifact.zip?sig=synthetic")
        self.assertIsNotNone(redirected)
        self.assertNotIn("authorization", {key.lower() for key in redirected.headers})
        self.assertEqual(request.get_header("Authorization"), "Bearer synthetic-token")

    def test_redirect_rejects_lookalikes_credentials_ports_and_plain_http(self):
        request = urllib.request.Request("https://api.github.com/example")
        for url in (
            "http://productionresultssa0.blob.core.windows.net/a",
            "https://productionresultssa0.blob.core.windows.net.evil.example/a",
            "https://user@productionresultssa0.blob.core.windows.net/a",
            "https://productionresultssa0.blob.core.windows.net:8443/a",
            "https://unrelated.blob.core.windows.net/a",
            "https://productionresultssa0.blob.core.windows.net/a#fragment",
        ):
            with self.subTest(url=url), self.assertRaisesRegex(RuntimeError, "Unexpected Actions"):
                QUALIFY.AssetRedirect().redirect_request(request, None, 302, "Found", {}, url)


if __name__ == "__main__":
    unittest.main(argv=[__file__, *remaining], verbosity=2)
