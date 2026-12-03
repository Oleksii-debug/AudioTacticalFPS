"""Owner handoff boundaries: no network and no private test fixtures."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[2] / "scripts" / "publish_owner_draft.py"
SPEC = importlib.util.spec_from_file_location("owner_draft_delivery", SOURCE)
delivery = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(delivery)
APP, TARGET = "a" * 40, "b" * 40


class FakeAPI:
    repository = "owner/repository"

    def __init__(self, failure=None):
        self.failure, self.events, self.assets = failure, [], {}
        self.release, self.next_id = None, 10

    def get(self, suffix):
        self.events.append(("get", suffix))
        if suffix == "":
            return dict(full_name=self.repository, default_branch="main")
        if suffix == "/commits/main":
            return dict(sha=TARGET)
        if suffix == "/git/commits/" + APP:
            return dict(sha=APP)
        if suffix == "/releases/7":
            return dict(self.release)
        if suffix == "/releases/7/assets?per_page=100":
            return list(self.assets.values())
        if suffix.startswith("/releases/assets/"):
            return self.assets[int(suffix.rsplit("/", 1)[1])]
        raise AssertionError(suffix)

    def application_commit(self, repository, commit):
        self.events.append(("application_commit", repository, commit))
        return dict(sha=commit)

    def create(self, body):
        self.events.append(("create", body))
        self.release = dict(body, id=7, published_at=None,
                            html_url="https://github.com/owner/repository/releases/tag/draft")
        if self.failure == "public":
            self.release["draft"] = False
        return dict(self.release)

    def hidden(self, suffix, *, binary=False):
        self.events.append(("anonymous", suffix, binary))
        if self.failure == "anonymous_release" and suffix == "/releases/7":
            raise delivery.DeliveryError("http_200")
        if self.failure == "anonymous_asset" and "/assets/" in suffix:
            raise delivery.DeliveryError("http_200")
        if self.failure == "rate_limit":
            raise delivery.DeliveryError("http_403")

    def hidden_download(self, tag, name):
        self.events.append(("anonymous_download", name))
        if self.failure == "anonymous_download":
            raise delivery.DeliveryError("http_302")
        if self.failure == "published_after_probe" and name == delivery.PROBE_NAME:
            self.release["draft"] = False

    def upload(self, release_id, row):
        self.events.append(("upload", row["name"]))
        value = dict(id=self.next_id, name=row["name"], size=row["bytes"],
                     digest="sha256:" + row["sha256"], state="uploaded")
        self.next_id += 1
        if self.failure == "remote_digest":
            value["digest"] = "sha256:" + "0" * 64
        self.assets[value["id"]] = value
        return value

    def delete(self, suffix):
        self.events.append(("delete", suffix))
        if suffix.startswith("/releases/assets/"):
            del self.assets[int(suffix.rsplit("/", 1)[1])]
        elif suffix == "/releases/7":
            self.release = None
        else:
            raise AssertionError(suffix)


class OwnerDraftTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.payload = self.root / "owner-kit.zip"
        self.payload.write_bytes(b"harmless complete archive fixture")
        self.manifest = self.root / "manifest.json"
        self.row = dict(file=self.payload.name, name=self.payload.name,
                        bytes=self.payload.stat().st_size,
                        sha256=hashlib.sha256(self.payload.read_bytes()).hexdigest())
        self.write_manifest([self.row])

    def write_manifest(self, rows):
        self.manifest.write_text(json.dumps(dict(schema=1, application_commit=APP,
                                                files=rows)), encoding="utf-8")

    def files(self):
        return delivery.read_manifest(self.root, self.manifest, APP)

    def run_publish(self, api, *, files=None, probe=False):
        return delivery.publish(api, APP, self.files() if files is None else files,
                                "123", "1", lambda value: None, probe_only=probe)

    def test_real_payload_waits_for_all_anonymous_probe_routes(self):
        api = FakeAPI()
        result = self.run_publish(api)
        payload_index = api.events.index(("upload", self.row["name"]))
        self.assertLess(api.events.index(("anonymous_download", delivery.PROBE_NAME)),
                        payload_index)
        probe_checks = [event for event in api.events[:payload_index]
                        if event[0] == "anonymous" and "/assets/" in event[1]]
        self.assertEqual([event[2] for event in probe_checks], [False, True])
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["application_commit"], APP)
        self.assertEqual(result["container_commit"], TARGET)
        self.assertTrue(api.release["draft"])
        self.assertEqual([row["name"] for row in api.assets.values()], [self.row["name"]])

    def test_visibility_and_remote_digest_failures_never_upload_payload(self):
        for failure in ("public", "anonymous_release", "anonymous_asset",
                        "anonymous_download", "rate_limit", "remote_digest",
                        "published_after_probe"):
            with self.subTest(failure=failure):
                api = FakeAPI(failure)
                with self.assertRaises(delivery.DeliveryError):
                    self.run_publish(api)
                self.assertNotIn(("upload", self.row["name"]), api.events)

    def test_probe_only_uses_no_owner_payload_and_deletes_its_own_empty_draft(self):
        api = FakeAPI()
        result = self.run_publish(api, files=[], probe=True)
        self.assertTrue(result["probe_release_deleted"])
        self.assertIsNone(api.release)
        self.assertEqual([event[1] for event in api.events if event[0] == "upload"],
                         [delivery.PROBE_NAME])
        self.assertEqual(result["assets"], [])

    def test_probe_only_rejects_payload_before_any_api_access(self):
        api = FakeAPI()
        with self.assertRaisesRegex(delivery.DeliveryError, "probe_has_payload"):
            self.run_publish(api, probe=True)
        self.assertEqual(api.events, [])

    def test_application_identity_is_separate_from_owner_container_repository(self):
        api = FakeAPI()
        result = delivery.publish(api, APP, self.files(), "123", "1", lambda value: None,
                                  application_repository="owner/application")
        self.assertEqual(result["application_repository"], "owner/application")
        self.assertEqual(result["repository"], "owner/repository")
        self.assertEqual(result["container_commit"], TARGET)
        self.assertIn(("application_commit", "owner/application", APP), api.events)
        self.assertIn("owner/application@" + APP, api.release["body"])

    def test_manifest_rejects_application_substitution(self):
        with self.assertRaisesRegex(delivery.DeliveryError, "manifest_identity"):
            delivery.read_manifest(self.root, self.manifest, TARGET)

    def test_manifest_rejects_missing_or_changed_bytes(self):
        self.payload.write_bytes(b"changed")
        with self.assertRaisesRegex(delivery.DeliveryError, "asset_size"):
            self.files()
        self.payload.write_bytes(b"x" * self.row["bytes"])
        with self.assertRaisesRegex(delivery.DeliveryError, "asset_bytes"):
            self.files()

    def test_no_path_traversal_or_windows_path_aliases(self):
        for value in ("../owner-kit.zip", "/owner-kit.zip", "a//owner-kit.zip",
                      "./owner-kit.zip", "C:owner-kit.zip", "a\\owner-kit.zip"):
            with self.subTest(value=value):
                self.write_manifest([dict(self.row, file=value)])
                with self.assertRaises(delivery.DeliveryError):
                    self.files()

    def test_linked_payload_is_rejected(self):
        linked = self.root / "linked.zip"
        try:
            linked.symlink_to(self.payload)
        except OSError:
            self.skipTest("host disallows symlink creation")
        self.write_manifest([dict(self.row, file=linked.name)])
        with self.assertRaisesRegex(delivery.DeliveryError, "linked_input"):
            self.files()

    def test_duplicate_paths_names_and_probe_name_are_rejected(self):
        for rows in ([self.row, dict(self.row, name="second.zip")],
                     [self.row, dict(self.row, name=self.row["name"].upper())],
                     [dict(self.row, name=delivery.PROBE_NAME)]):
            with self.subTest(rows=rows):
                self.write_manifest(rows)
                with self.assertRaises(delivery.DeliveryError):
                    self.files()

    def test_upload_refuses_input_changed_after_review_before_network(self):
        row = self.files()[0]
        self.payload.write_bytes(b"changed after validation")
        api = delivery.GitHub("owner/repository", "test-token-only")
        with patch.object(api, "_connection") as connect:
            with self.assertRaisesRegex(delivery.DeliveryError, "input_changed_before_upload"):
                api.upload(7, row)
            connect.assert_not_called()

    def test_redirect_is_not_followed_and_anonymous_request_has_no_token(self):
        class Reply:
            status = 302

        class Connection:
            def __init__(self):
                self.calls = []
            def request(self, method, path, **kwargs):
                self.calls.append((method, path, kwargs))
            def getresponse(self):
                return Reply()
            def close(self):
                pass

        connection = Connection()
        api = delivery.GitHub("owner/repository", "private-test-token")
        with patch.object(api, "_connection", return_value=connection):
            with self.assertRaisesRegex(delivery.DeliveryError, "http_302"):
                api.hidden("/releases/7")
        self.assertEqual(len(connection.calls), 1)
        self.assertNotIn("Authorization", connection.calls[0][2]["headers"])

    def test_credentials_cannot_be_sent_to_download_or_arbitrary_host(self):
        api = delivery.GitHub("owner/repository", "private-test-token")
        with patch.object(api, "_connection") as connect:
            for host in ("github.com", "example.invalid", "uploads.github.com"):
                with self.assertRaisesRegex(delivery.DeliveryError, "credential_host"):
                    api.request("GET", "/test", host=host)
            connect.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
