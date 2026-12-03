"""Portable contracts for private metadata inspection; no owner payload or network."""
from __future__ import annotations
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import stat
import tempfile
import time
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def module(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


inspect = module("dev4_metadata_contract_source", "scripts/inspect_dev4_owner_metadata.py")
publisher = module("dev4_metadata_contract_publisher", "scripts/publish_owner_draft.py")


class Dev4MetadataContracts(unittest.TestCase):
    def test_git_blob_identity_uses_the_binary_separator(self):
        self.assertEqual(inspect.blob(b"abc"), "f2ba8f84ab5c1bce84a7b441cb1959cfc7093b7f")

    def test_unsafe_archive_names_and_types_are_refused(self):
        for name in ("../x", "/x", "a//x", "a/./x", "a\\x", "C:x", "a/x."):
            with self.subTest(name=name), self.assertRaises(inspect.Refused):
                inspect.ordinary_member(zipfile.ZipInfo(name))
        link = zipfile.ZipInfo("link")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        with self.assertRaises(inspect.Refused):
            inspect.ordinary_member(link)

    def test_metadata_inspection_does_not_execute_source(self):
        config = {"python": "runtime/python.exe", "python_version": "3.14.0",
                  "worker": "worker.py", "catalog": "voices/catalog.json"}
        source = b"raise RuntimeError('private source must never execute')\n"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "metadata.zip"
            with zipfile.ZipFile(path, "w") as output:
                output.writestr("runtime.json", json.dumps(config))
                output.writestr("worker.py", source)
            result = inspect.inspect(path, "tools", time.monotonic() + 10)
        self.assertEqual(result["member_count"], 2)
        self.assertFalse(result["archive_members_executed"])
        self.assertFalse(result["archive_members_extracted"])
        self.assertEqual([row["version"] for row in result["python_version_candidates"]], ["3.14.0"])
        self.assertTrue(any(row["value"] == "runtime/python.exe" for row in result["facts"]))
        selected = next(row for row in result["files"] if row["path"] == "worker.py")
        self.assertEqual(selected["sha256"], hashlib.sha256(source).hexdigest())
        self.assertNotIn("private source must never execute", json.dumps(result))

    def test_sensitive_fields_and_urls_are_not_projected(self):
        facts, counters = [], {"nodes": 0, "facts_omitted": 0}
        inspect.json_facts({"api_token": "KEEP_PRIVATE", "runtime_secret": {"python": "ALSO_PRIVATE"},
                           "python_url": "https://example.invalid/?token=KEEP_PRIVATE",
                           "runtime": {"python": "runtime/python.exe", "version": "3.14.0"}},
                          "config.json", "tools", facts, counters)
        raw = json.dumps(facts)
        self.assertNotIn("KEEP_PRIVATE", raw)
        self.assertNotIn("ALSO_PRIVATE", raw)
        self.assertNotIn("https://", raw)
        self.assertIn("runtime/python.exe", raw)

    def test_casefold_archive_alias_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "metadata.zip"
            with zipfile.ZipFile(path, "w") as output:
                output.writestr("config.json", "{}")
                output.writestr("CONFIG.json", "{}")
            with self.assertRaises(inspect.Refused):
                inspect.inspect(path, "tools", time.monotonic() + 10)

    def test_directory_entries_are_inventory_only(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "metadata.zip"
            with zipfile.ZipFile(path, "w") as output:
                output.writestr("folder/", b"")
                output.writestr("folder/runtime.json", '{"python":"python.exe"}')
            result = inspect.inspect(path, "tools", time.monotonic() + 10)
            self.assertFalse((Path(directory) / "folder").exists())
        self.assertEqual(result["member_count"], 2)
        self.assertEqual(len(result["files"]), 1)

    @staticmethod
    def draft_api(*, change_reply=False):
        state = {"id": 1, "tag": "owned", "container_commit": "a" * 40,
                 "assets": [{"id": 2}], "status": "PASS"}
        class API:
            base = "/repos/owner/repository"
            def __init__(self):
                self.events = []
                self.value = {"id": 1, "tag_name": "owned", "target_commitish": "a" * 40,
                              "draft": True, "published_at": None, "body": "Owner notice",
                              "name": "Owner handoff", "assets": [{"id": 2}]}
            def get(self, suffix):
                self.events.append(("get", suffix))
                return copy.deepcopy(self.value)
            def hidden(self, suffix):
                self.events.append(("hidden", suffix))
            def request(self, method, path, *, body):
                self.events.append(("patch", method, path, copy.deepcopy(body)))
                self.value.update(copy.deepcopy(body))
                if change_reply:
                    self.value["draft"] = False
                return copy.deepcopy(self.value)
        return API(), state

    def test_private_projection_preserves_draft_identity(self):
        api, state = self.draft_api()
        checksum = inspect.append_private_body(api, publisher, state, {"metadata": "PRIVATE"})
        patches = [event for event in api.events if event[0] == "patch"]
        self.assertEqual(len(patches), 1)
        body = patches[0][3]
        self.assertEqual((patches[0][1], body["tag_name"], body["target_commitish"]),
                         ("PATCH", "owned", "a" * 40))
        self.assertTrue(body["draft"])
        self.assertEqual([event[0] for event in api.events],
                         ["get", "hidden", "patch", "get", "hidden"])
        self.assertEqual(checksum, hashlib.sha256(body["body"].encode()).hexdigest())
        self.assertEqual(json.loads(body["body"])["private_dev4_metadata"], {"metadata": "PRIVATE"})

    def test_private_projection_refuses_a_published_reply(self):
        api, state = self.draft_api(change_reply=True)
        with self.assertRaises(publisher.DeliveryError):
            inspect.append_private_body(api, publisher, state, {"metadata": "PRIVATE"})
        self.assertEqual(len([event for event in api.events if event[0] == "patch"]), 1)


if __name__ == "__main__":
    unittest.main()
