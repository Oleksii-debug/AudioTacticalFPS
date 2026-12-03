"""Focused offline refusal/identity cases for the read-only MusicGen receiver."""
from copy import deepcopy
import hashlib
import importlib.util
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

spec = importlib.util.spec_from_file_location("musicgen_readonly_receiver",
    Path(__file__).with_name("acquire_qualified_musicgen_runtime.py"))
target = importlib.util.module_from_spec(spec)
spec.loader.exec_module(target)


def identity(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def fixtures():
    payloads = {target.NAMES[0]: b"zip", target.NAMES[1]: b"{}", target.NAMES[2]: b"guide"}
    runtime = {"archive_bytes": 3, "archive_sha256": identity(b"zip")["sha256"],
               "manifest_sha256": "b" * 64, "source_commit": "a" * 40,
               "workflow_run_id": 12, "files": 3, "unpacked_bytes": 99}
    binding = {"schema": "res05-qualified-runtime-provider/1", "repository": target.REPOSITORY,
               "source_commit": runtime["source_commit"], "workflow_run_id": 12,
               "workflow_run_attempt": 1, "files": {name: identity(raw) for name, raw in payloads.items()},
               "storage": {"kind": "actions-artifact", "artifact_id": 98,
                   "artifact_name": "res05-windows-musicgen-runtime-12",
                   "bytes": 300, "sha256": "c" * 64}}
    return runtime, binding, payloads


def draft(binding):
    value = deepcopy(binding)
    value["storage"] = {"kind": "draft-release", "release_id": 45, "tag": "musicgen-local-runtime-12-1",
        "storage_anchor_commit": "d" * 40, "assets": {name: 101 + index for index, name in enumerate(target.NAMES)}}
    return value


class Response:
    def __init__(self, status, raw=b"", headers=None):
        self.status, self.body = status, io.BytesIO(raw)
        self.headers = {name.casefold(): value for name, value in (headers or {}).items()}

    def getheader(self, name):
        return self.headers.get(name.casefold())

    def read(self, size=-1):
        return self.body.read(size)


class Connection:
    def __init__(self, host, response, requests):
        self.host, self.response, self.requests = host, response, requests

    def request(self, method, path, headers):
        self.requests.append((self.host, method, path, dict(headers)))

    def getresponse(self):
        return self.response

    def close(self):
        pass


def client(responses):
    output = target.GitHub("synthetic-read-only-token")
    requests, hosts = [], []
    queue = list(responses)
    def connect(host):
        hosts.append(host)
        if not queue:
            raise AssertionError("Unexpected further network request")
        return Connection(host, queue.pop(0), requests)
    output.connect = connect
    return output, requests, hosts


class RuntimeAcquisitionTests(unittest.TestCase):
    def test_fixed_runtime_identity_is_required_for_both_supported_providers(self):
        runtime, binding, _ = fixtures()
        self.assertEqual(target.validate_binding(binding, runtime), binding)
        retained = draft(binding)
        self.assertEqual(target.validate_binding(retained, runtime), retained)
        for value in (binding, retained):
            changed = deepcopy(value)
            changed["files"][target.NAMES[0]]["sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "archive identity"):
                target.validate_binding(changed, runtime)

    def test_missing_remote_artifact_digest_cannot_authorize_readback(self):
        _, binding, _ = fixtures()
        value = {"id": 98, "name": binding["storage"]["artifact_name"], "size_in_bytes": 300,
                 "expired": False, "workflow_run": {"id": 12, "head_sha": "a" * 40}}
        with self.assertRaisesRegex(ValueError, "Actions metadata"):
            target.artifact_identity(value, binding)
        value["digest"] = "sha256:" + binding["storage"]["sha256"]
        target.artifact_identity(value, binding)

    def test_draft_anchor_is_distinct_from_source_and_must_remain_unpublished(self):
        _, value, _ = fixtures()
        binding = draft(value)
        release = {"id": 45, "draft": True, "prerelease": True, "published_at": None,
                   "tag_name": "musicgen-local-runtime-12-1", "target_commitish": "d" * 40}
        target.release_identity(release, binding)
        changed = dict(release, target_commitish="a" * 40)
        with self.assertRaisesRegex(ValueError, "exact unpublished"):
            target.release_identity(changed, binding)
        with self.assertRaisesRegex(ValueError, "exact unpublished"):
            target.release_identity(dict(release, draft=False, published_at="2026-12-03T00:00:00Z"), binding)

    def test_explicit_attempt_endpoint_does_not_invent_an_optional_job_field(self):
        _, binding, _ = fixtures()
        run = {"id": 12, "head_sha": "a" * 40, "run_attempt": 1, "path": target.WORKFLOW,
               "head_branch": target.BRANCH, "event": "push", "status": "completed",
               "conclusion": "success", "repository": {"full_name": target.REPOSITORY}}
        # The documented job schema need not include a run_attempt member.
        job = {"id": 999, "name": "native-musicgen", "run_id": 12, "head_sha": "a" * 40,
               "status": "completed", "conclusion": "success"}
        calls = []
        def get(path):
            calls.append(path)
            if path == target.API + "/actions/runs/12":
                return run
            self.assertEqual(path, target.API + "/actions/runs/12/attempts/1/jobs?per_page=100")
            return {"total_count": 1, "jobs": [job]}
        receiver = SimpleNamespace(get=get)
        self.assertEqual(target.run_identity(receiver, binding)["job_id"], 999)
        self.assertEqual(len(calls), 2)
        job["head_sha"] = "e" * 40
        with self.assertRaisesRegex(ValueError, "producer job"):
            target.run_identity(receiver, binding)

    def test_storage_redirect_receives_no_bearer_and_bytes_are_read_back(self):
        data = b"small authored runtime fixture"
        routes = (
            ("/releases/assets/101", "application/octet-stream", "release-assets.githubusercontent.com"),
            ("/actions/artifacts/98/zip", "application/vnd.github+json", "reviewed.blob.core.windows.net"),
        )
        for suffix, accept, host in routes:
            with self.subTest(path=suffix):
                receiver, requests, hosts = client([
                    Response(302, headers={"Location": "https://" + host + "/owned?signature=temporary"}),
                    Response(200, data)])
                with TemporaryDirectory() as directory, patch.object(
                        target.shutil, "disk_usage", return_value=SimpleNamespace(free=2 * target.GIB)):
                    path = Path(directory) / "file.zip"
                    self.assertEqual(receiver.download(target.API + suffix, path, identity(data)), identity(data))
                    self.assertEqual(path.read_bytes(), data)
                self.assertEqual(hosts, ["api.github.com", host])
                self.assertEqual([row[1] for row in requests], ["GET", "GET"])
                self.assertEqual(requests[0][3]["Accept"], accept)
                self.assertIn("Authorization", requests[0][3])
                self.assertNotIn("Authorization", requests[1][3])
                self.assertNotIn("synthetic-read-only-token", repr(requests[1]))
                self.assertNotIn("Cookie", requests[1][3])
                self.assertNotIn("Accept", requests[1][3])
                self.assertNotIn("X-GitHub-Api-Version", requests[1][3])

    def test_unreviewed_redirect_is_refused_before_any_second_request(self):
        receiver, requests, hosts = client([
            Response(302, headers={"Location": "https://attacker.invalid/runtime.zip"})])
        with TemporaryDirectory() as directory:
            path = Path(directory) / "file.zip"
            with self.assertRaisesRegex(ValueError, "outside reviewed"):
                receiver.download(target.API + "/actions/artifacts/98/zip", path, identity(b"bad"))
            self.assertFalse(path.exists())
        self.assertEqual(hosts, ["api.github.com"])
        self.assertEqual(len(requests), 1)

    def test_downloaded_content_cannot_pass_with_the_right_length_and_wrong_hash(self):
        receiver, _, _ = client([Response(200, b"bad")])
        with TemporaryDirectory() as directory, patch.object(
                target.shutil, "disk_usage", return_value=SimpleNamespace(free=2 * target.GIB)):
            with self.assertRaisesRegex(ValueError, "differ"):
                receiver.download(target.API + "/releases/assets/101",
                    Path(directory) / "file.zip", identity(b"good"[:3]))

    def test_outer_archive_refuses_extra_and_traversal_members_without_extraction(self):
        _, binding, payloads = fixtures()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path, stage = root / "artifact.zip", root / "stage"
            stage.mkdir()
            with zipfile.ZipFile(path, "w") as archive:
                for name, raw in payloads.items():
                    archive.writestr(name, raw)
                archive.writestr("../outside", b"refused")
            with self.assertRaisesRegex(ValueError, "three flat"):
                target.extract_outer(path, stage, binding)
            self.assertEqual(list(stage.iterdir()), [])
            self.assertFalse((root / "outside").exists())

    def test_outer_archive_restores_only_three_exact_hash_bound_files(self):
        _, binding, payloads = fixtures()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path, stage = root / "artifact.zip", root / "stage"
            stage.mkdir()
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name, raw in payloads.items():
                    archive.writestr(name, raw)
            target.extract_outer(path, stage, binding)
            self.assertEqual({p.name: p.read_bytes() for p in stage.iterdir()}, payloads)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(RuntimeAcquisitionTests)
    assert suite.countTestCases() == 9
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun == 9 and not result.skipped else 1)
