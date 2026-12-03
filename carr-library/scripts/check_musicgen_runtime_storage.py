"""Draft storage transport contracts only; no native inference is simulated."""
from contextlib import ExitStack
import copy
import hashlib
import io
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import store_musicgen_runtime as helper

SOURCE, ANCHOR = "a" * 40, "c" * 40
ENV = {"GITHUB_REPOSITORY": helper.REPOSITORY, "GITHUB_SHA": SOURCE, "GITHUB_RUN_ID": "12345",
       "GITHUB_RUN_ATTEMPT": "1", "MUSICGEN_UPLOAD_OUTCOME": "failure",
       "MUSICGEN_QUALIFICATION_OUTCOME": "success", "MUSICGEN_PACK_OUTCOME": "success"}


class Client:
    def __init__(self):
        self.repo = {"id": 17, "full_name": helper.REPOSITORY, "private": False,
                     "visibility": "public", "default_branch": "main"}
        self.run = {"id": 12345, "head_sha": SOURCE, "run_attempt": 1, "head_branch": helper.BRANCH,
                    "path": helper.WORKFLOW, "event": "push", "repository": {"id": 17}}
        self.calls, self.uploaded, self.readbacks = [], [], []
        self.release, self.published, self.extra, self.bad_readback = None, False, False, False

    def api(self, method, path, payload=None, *, allow_missing=False):
        self.calls.append((method, path, copy.deepcopy(payload)))
        if path == helper.API:
            return dict(self.repo)
        if path.endswith("/actions/runs/12345"):
            return copy.deepcopy(self.run)
        if "/git/ref/heads/" in path:
            return {"object": {"type": "commit", "sha": ANCHOR}}
        if "/git/ref/tags/" in path:
            return None
        if method == "POST" and path == helper.API + "/releases":
            self.release = dict(payload, id=42, published_at=None, assets=[],
                html_url="https://github.com/" + helper.REPOSITORY + "/releases/tag/untagged-test",
                upload_url="https://uploads.github.com" + helper.API + "/releases/42/assets{?name,label}")
            if self.published:
                self.release["draft"] = False
            return copy.deepcopy(self.release)
        if path.endswith("/assets?per_page=100"):
            return copy.deepcopy(self.uploaded + ([{"name": "unexpected.bin"}] if self.extra else []))
        if path == helper.API + "/releases/42":
            return copy.deepcopy(self.release)
        raise AssertionError((method, path))

    def upload(self, release, asset):
        asset.check()
        record = {"id": len(self.uploaded) + 1, "name": asset.name, "state": "uploaded",
                  "size": asset.size, "digest": "sha256:" + asset.sha256}
        self.uploaded.append(record)
        return dict(record)

    def readback(self, remote, asset):
        self.readbacks.append(asset.name)
        return {"status": "PASS", "bytes": asset.size, "sha256": "0" * 64 if self.bad_readback else asset.sha256}


class DraftStorageContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="musicgen-storage-unit-")
        self.root = Path(self.temporary.name)
        self.held, self.client = ExitStack(), Client()
        self.assets = []
        archive = self.root / helper.NAMES[0]
        archive.write_bytes(b"synthetic storage-contract bytes; not a runtime")
        archive_asset = helper.Asset(archive, self.held)
        self.transfer = {"schema": "res05-musicgen-runtime-transfer/1", "status": "PASS", "source_commit": SOURCE,
            "workflow_run_id": 12345, "native_component_inference": "PASS", "standard_installed_product": "NOT_RUN",
            "model_files_included": False, "generated_audio_included": False,
            "archive": {"name": archive_asset.name, "bytes": archive_asset.size, "sha256": archive_asset.sha256}}
        sidecar = self.root / helper.NAMES[1]
        sidecar.write_bytes(helper.encoded(self.transfer))
        guide = self.root / helper.NAMES[2]
        guide.write_bytes(b"unit storage guide; no product acceptance")
        self.assets = [archive_asset, helper.Asset(sidecar, self.held), helper.Asset(guide, self.held)]
        inventory = {"files": 3, "bytes": 321, "manifest_sha256": "d" * 64}
        self.qualification = {"status": "PASS", "source": {"source_commit": SOURCE},
            "model_runtime_manifest": dict(inventory),
            "native_inference": {"status": "PASS", "actual_musicgen_inference": "PASS", "windows_inference": "PASS",
                "application_origin": "installed-wheel", "execution_platform": "win32", "frames": 96000,
                "sample_rate": 48000, "duration_seconds": 2, "inventory": dict(inventory),
                "standard_installed_product": "NOT_RUN"}}

    def tearDown(self):
        self.held.close()
        self.temporary.cleanup()

    def store(self, **overrides):
        values = dict(assets=self.assets, qualification=self.qualification, transfer=self.transfer, environment=ENV)
        values.update(overrides)
        return helper.store(self.client, **values)

    def no_creation(self):
        self.assertFalse(any(method == "POST" for method, _, _ in self.client.calls))

    def test_exact_fallback_retains_only_three_assets_with_complete_readbacks(self):
        result = self.store()
        self.assertEqual(result["primary_artifact_upload"], "failure")
        self.assertEqual(result["source_commit"], SOURCE)
        self.assertEqual(result["storage_anchor_commit"], ANCHOR)
        self.assertTrue(result["draft"])
        self.assertFalse(result["public_release_published"])
        self.assertEqual(set(self.client.readbacks), set(helper.NAMES))
        self.assertEqual(len(result["assets"]), 3)
        self.assertEqual({method for method, _, _ in self.client.calls}, {"GET", "POST"})

    def test_primary_success_never_creates_a_fallback_release(self):
        with self.assertRaisesRegex(ValueError, "actual failed artifact"):
            self.store(environment=dict(ENV, MUSICGEN_UPLOAD_OUTCOME="success"))
        self.no_creation()

    def test_unsuccessful_packing_never_creates_a_fallback_release(self):
        with self.assertRaisesRegex(ValueError, "successful qualification"):
            self.store(environment=dict(ENV, MUSICGEN_PACK_OUTCOME="failure"))
        self.no_creation()

    def test_other_workflow_source_cannot_reuse_the_candidate_receipts(self):
        self.client.run["head_sha"] = "f" * 40
        with self.assertRaisesRegex(ValueError, "exact candidate workflow"):
            self.store()
        self.no_creation()

    def test_matching_remote_metadata_cannot_replace_actual_downloaded_byte_verification(self):
        self.client.bad_readback = True
        with self.assertRaisesRegex(ValueError, "complete downloaded readback"):
            self.store()
        self.assertEqual(len(self.client.uploaded), 1)

    def test_published_or_extra_asset_container_never_returns_pass(self):
        self.client.published = True
        with self.assertRaisesRegex(ValueError, "unpublished draft"):
            self.store()
        self.assertEqual(self.client.uploaded, [])
        self.client = Client()
        self.client.extra = True
        with self.assertRaisesRegex(ValueError, "missing or extra"):
            self.store()

    def test_readback_drops_authorization_before_storage_and_checks_real_bytes(self):
        asset, calls = self.assets[0], []
        data = asset.path.read_bytes()
        class Response(io.BytesIO):
            def __init__(self, status, value, headers):
                super().__init__(value)
                self.status, self.headers = status, headers
            def getheader(self, key):
                return self.headers.get(key)
        class Connection:
            def __init__(self, host, timeout):
                self.host = host
            def request(self, method, path, headers):
                calls.append((self.host, method, path, dict(headers)))
            def getresponse(self):
                if self.host == "api.github.com":
                    return Response(302, b"", {"Location": "https://release-assets.githubusercontent.com/fixed?signature=public-fixture"})
                return Response(200, data, {})
            def close(self):
                pass
        with patch.object(helper.http.client, "HTTPSConnection", Connection):
            value = helper.GitHub("synthetic-job-token").readback({"id": 7}, asset)
        self.assertEqual(value, {"status": "PASS", "bytes": len(data), "sha256": asset.sha256})
        self.assertIn("Authorization", calls[0][3])
        self.assertNotIn("Authorization", calls[1][3])
        self.assertNotIn("Cookie", calls[1][3])
        for wrong in (data[:-1], data + b"x", b"x" * len(data)):
            with self.subTest(length=len(wrong)), self.assertRaises(ValueError):
                helper.readback_bytes(io.BytesIO(wrong), asset)

    def test_provider_asset_size_limit_is_checked_before_open_or_network(self):
        with patch.object(helper, "ordinary", return_value=SimpleNamespace(st_size=helper.MAX_ASSET + 1)):
            with self.assertRaisesRegex(ValueError, "release byte budget"):
                helper.Asset(self.root / "too-large.zip", self.held)
        self.no_creation()


if __name__ == "__main__":
    unittest.main()
