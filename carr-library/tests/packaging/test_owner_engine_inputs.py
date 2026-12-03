"""Synthetic draft-input contracts; no credentials, owner payload or network calls."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


reader = load("engine_owner_input_contracts", "scripts/materialize_owner_engine_input.py")
publisher = load("engine_owner_draft_contracts", "scripts/publish_owner_draft.py")


def row(data=b"abc"):
    return {"id": 71, "name": "synthetic.zip", "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def remote(value):
    return {"id": value["id"], "name": value["name"], "state": "uploaded",
            "size": value["bytes"], "digest": "sha256:" + value["sha256"]}


class API:
    base = "/repos/" + reader.REPOSITORIES["piper"]
    token = "synthetic-private-token"

    def __init__(self, value):
        self.value, self.hidden_calls = value, []

    def get(self, suffix):
        return remote(self.value)

    def hidden(self, suffix, **kwargs):
        self.hidden_calls.append((suffix, kwargs))


class Response:
    def __init__(self, status, data=b"", **headers):
        self.status, self.data, self.headers = status, io.BytesIO(data), headers

    def getheader(self, name):
        return self.headers.get(name)

    def read(self, count):
        return self.data.read(count)


class Connections:
    def __init__(self, responses):
        self.responses, self.calls, self.closed = list(responses), [], []

    def factory(self, host, **options):
        index, response = len(self.calls), self.responses.pop(0)
        self.calls.append({"host": host, "options": options})

        def request(method, path, *, headers):
            self.calls[index].update(method=method, path=path, headers=headers)

        return SimpleNamespace(request=request, getresponse=lambda: response,
                               close=lambda: self.closed.append(index))


class PrivateInputContracts(unittest.TestCase):
    def test_committed_contract_requires_both_exact_donor_files_for_each_engine(self):
        for engine in reader.CONTRACT_PATHS:
            with self.subTest(engine=engine):
                value, checksum = reader.contract(ROOT.parent, engine)
                self.assertEqual(value["application_commit"], reader.INPUT_APPLICATION)
                self.assertNotEqual(value["application_commit"], reader.CONSUMING_APPLICATION)
                self.assertEqual(value["repository"], reader.REPOSITORIES[engine])
                self.assertEqual(value["release"]["asset_count"], reader.ASSET_COUNTS[engine])
                self.assertEqual(checksum, reader.CONTRACT_SHA256[engine])
                self.assertEqual(set(value["files"]), {"archive", "qualification"})
                self.assertEqual(len({row["id"] for row in value["files"].values()}), 2)
                for key, (name, size) in reader.EXPECTED[engine].items():
                    self.assertEqual((value["files"][key]["name"], value["files"][key]["bytes"]), (name, size))
                with tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    path = root / reader.CONTRACT_PATHS[engine]
                    path.parent.mkdir(parents=True)
                    for mutation in ("size", "name", "digest", "id", "repository", "release"):
                        bad = json.loads(json.dumps(value))
                        if mutation == "size":
                            bad["files"]["archive"]["bytes"] += 1
                        elif mutation == "name":
                            bad["files"]["archive"]["name"] = "../owner.zip"
                        elif mutation == "digest":
                            bad["files"]["archive"]["sha256"] = "B" * 64
                        elif mutation == "id":
                            bad["files"]["archive"]["id"] = bad["files"]["qualification"]["id"]
                        elif mutation == "repository":
                            bad["repository"] = "another/repository"
                        else:
                            bad["release"]["asset_count"] -= 1
                        path.write_bytes(reader.encoded(bad))
                        with self.subTest(mutation=mutation), self.assertRaisesRegex(ValueError, "contract_identity"):
                            reader.contract(root, engine)

    def test_cross_engine_contract_is_refused_before_asset_admission(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / reader.CONTRACT_PATHS["piper"]
            path.parent.mkdir(parents=True)
            path.write_bytes((ROOT.parent / reader.CONTRACT_PATHS["musicgen"]).read_bytes())
            with self.assertRaisesRegex(ValueError, "contract_identity"):
                reader.contract(root, "piper")

    def test_unknown_engine_is_refused_before_reading_a_path(self):
        with patch.object(reader.Path, "read_bytes") as read:
            with self.assertRaisesRegex(ValueError, "engine_scope"):
                reader.contract(ROOT.parent, "../another-engine")
        read.assert_not_called()

    def test_guard_requires_hidden_draft_and_both_exact_asset_memberships(self):
        value = {"release": {"id": 42, "tag": "resonance-owner-123-1-deadbeef",
                            "container_commit": "a" * 40, "asset_count": 8},
                 "files": {"worker": row(), "natural": {**row(), "id": 72, "name": "second.zip"}}}
        release = {"id": 42, "draft": True, "published_at": None, "tag_name": value["release"]["tag"],
                   "target_commitish": "a" * 40,
                   "assets": [remote(item) for item in value["files"].values()] + [{"id": i} for i in range(6)]}
        hidden = []
        api = SimpleNamespace(get=lambda _suffix: release, hidden=lambda suffix: hidden.append(suffix))
        reader.guard(api, publisher, value)
        self.assertEqual(hidden, ["/releases/42"])
        for mutation in ("published", "digest", "membership"):
            changed = json.loads(json.dumps(release))
            if mutation == "published":
                changed["draft"] = False
            elif mutation == "digest":
                changed["assets"][0]["digest"] = "sha256:" + "0" * 64
            else:
                changed["assets"][0]["id"] = 999
            api.get = lambda _suffix, changed=changed: changed
            with self.subTest(mutation=mutation), self.assertRaises(publisher.DeliveryError if mutation != "membership" else ValueError):
                reader.guard(api, publisher, value)

    def test_redirect_sends_credentials_only_to_api_and_rechecks_exact_downloaded_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            value, api = row(), API(row())
            calls = Connections([Response(302, Location="https://release-assets.githubusercontent.com/fixture?sig=synthetic"),
                                 Response(200, b"abc", **{"Content-Length": "3"})])
            with patch.object(reader.http.client, "HTTPSConnection", side_effect=calls.factory):
                observed = reader.download(api, publisher, value, Path(directory), reader.time.monotonic() + 30)
            self.assertEqual(Path(observed["path"]).read_bytes(), b"abc")
            self.assertEqual(calls.calls[0]["headers"]["Authorization"], "Bearer " + api.token)
            self.assertNotIn("Authorization", calls.calls[1]["headers"])
            self.assertEqual([item["host"] for item in calls.calls], ["api.github.com", "release-assets.githubusercontent.com"])
            self.assertEqual(calls.closed, [0, 1])
            self.assertEqual(api.hidden_calls, [("/releases/assets/71", {}),
                                               ("/releases/assets/71", {"binary": True})])

    def test_unapproved_redirect_is_refused_before_another_connection(self):
        for location in ("http://release-assets.githubusercontent.com/a", "https://example.invalid/a",
                         "https://user:secret@release-assets.githubusercontent.com/a",
                         "https://api.github.com/another-authenticated-endpoint",
                         "https://release-assets.githubusercontent.com:8443/a"):
            with self.subTest(location=location), tempfile.TemporaryDirectory() as directory:
                calls = Connections([Response(302, Location=location)])
                with patch.object(reader.http.client, "HTTPSConnection", side_effect=calls.factory):
                    with self.assertRaisesRegex(ValueError, "redirect_host"):
                        reader.download(API(row()), publisher, row(), Path(directory), reader.time.monotonic() + 30)
                self.assertEqual(len(calls.calls), 1)
                self.assertEqual(calls.closed, [0])
                self.assertEqual(list(Path(directory).iterdir()), [])

    def test_wrong_digest_refuses_publication_and_removes_only_its_partial(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            preserved = root / "unrelated.txt"
            preserved.write_bytes(b"keep")
            calls = Connections([Response(200, b"abd", **{"Content-Length": "3"})])
            with patch.object(reader.http.client, "HTTPSConnection", side_effect=calls.factory):
                with self.assertRaisesRegex(ValueError, "input_identity"):
                    reader.download(API(row()), publisher, row(), root, reader.time.monotonic() + 30)
            self.assertEqual([path.name for path in root.iterdir()], ["unrelated.txt"])
            self.assertEqual(preserved.read_bytes(), b"keep")

    def test_length_and_stream_growth_refuse_an_output(self):
        for headers in ({"Content-Length": "4"}, {}):
            with self.subTest(headers=headers), tempfile.TemporaryDirectory() as directory:
                calls = Connections([Response(200, b"abcd", **headers)])
                with patch.object(reader.http.client, "HTTPSConnection", side_effect=calls.factory):
                    with self.assertRaisesRegex(ValueError, "asset_content_length|input_grew"):
                        reader.download(API(row()), publisher, row(), Path(directory), reader.time.monotonic() + 30)
                self.assertEqual(list(Path(directory).iterdir()), [])
                self.assertEqual(calls.closed, [0])

    def test_existing_output_is_never_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / row()["name"]
            path.write_bytes(b"original")
            with patch.object(reader.http.client, "HTTPSConnection") as connection:
                with self.assertRaisesRegex(ValueError, "input_exists"):
                    reader.download(API(row()), publisher, row(), root, reader.time.monotonic() + 30)
            connection.assert_not_called()
            self.assertEqual(path.read_bytes(), b"original")

    def test_expired_deadline_prevents_native_download_connection(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(reader.http.client, "HTTPSConnection") as connection:
                with self.assertRaisesRegex(ValueError, "input_deadline"):
                    reader.download(API(row()), publisher, row(), Path(directory), reader.time.monotonic() - 1)
            connection.assert_not_called()
            self.assertEqual(list(Path(directory).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
