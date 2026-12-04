"""Synthetic draft-input contracts; no credentials, owner payload or network calls."""
from contextlib import contextmanager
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


reader = load("marian_conversion_input_contracts", "scripts/materialize_marian_conversion_input.py")
publisher = load("engine_owner_draft_contracts", "scripts/publish_owner_draft.py")


def row(data=b"abc"):
    return {"id": 71, "name": "synthetic.zip", "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def remote(value):
    return {"id": value["id"], "name": value["name"], "state": "uploaded",
            "size": value["bytes"], "digest": "sha256:" + value["sha256"]}


ENGINE = "marian-conversion"


def fixture():
    payloads = {"archive": b"synthetic conversion ZIP\n",
                "conversion": b'{"schema":"resonance-marian-conversion-qualification/1","status":"PASS"}\n'}
    expected = {key: (reader.EXPECTED[ENGINE][key][0], len(raw), hashlib.sha256(raw).hexdigest())
                for key, raw in payloads.items()}
    value = {"schema": 2, "repository": reader.REPOSITORIES[ENGINE],
             "application_commit": reader.INPUT_APPLICATION,
             "application_tree": reader.INPUT_APPLICATION_TREE,
             "release": {"id": 42, "tag": "resonance-owner-123-1-deadbeef",
                         "container_commit": "a" * 40, "asset_count": 2},
             "files": {key: {"id": 100 + index, "name": name, "bytes": size, "sha256": checksum}
                       for index, (key, (name, size, checksum)) in enumerate(expected.items())}}
    return value, expected


@contextmanager
def admitted_fixture(root):
    value, expected = fixture()
    path = root / reader.CONTRACT_PATHS[ENGINE]
    path.parent.mkdir(parents=True)
    raw = reader.encoded(value)
    path.write_bytes(raw)
    with patch.dict(reader.EXPECTED, {ENGINE: expected}), patch.dict(
            reader.CONTRACT_SHA256, {ENGINE: hashlib.sha256(raw).hexdigest()}):
        yield value, path


class API:
    base = "/repos/" + reader.REPOSITORIES["marian-conversion"]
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
    def test_exact_two_asset_contract_fixture_and_original_hash_refusals(self):
        engine = ENGINE
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with admitted_fixture(root) as (expected, path):
                value, checksum = reader.contract(root, engine)
                self.assertEqual(value, expected)
                self.assertEqual(value["schema"], 2)
                self.assertEqual(value["application_commit"], reader.INPUT_APPLICATION)
                self.assertEqual(value["application_tree"], reader.INPUT_APPLICATION_TREE)
                self.assertEqual(value["application_commit"], reader.CONSUMING_APPLICATION)
                self.assertEqual(value["application_tree"], reader.CONSUMING_APPLICATION_TREE)
                self.assertEqual(value["repository"], reader.REPOSITORIES[engine])
                self.assertEqual(value["release"]["asset_count"], 2)
                self.assertEqual(checksum, reader.CONTRACT_SHA256[engine])
                self.assertEqual(set(value["files"]), {"archive", "conversion"})
                self.assertEqual(len({item["id"] for item in value["files"].values()}), 2)
                self.assertEqual(value["files"]["archive"]["name"],
                                 "Resonance-Marian-EN-UK-Conversion-Inputs.zip")
                self.assertEqual(value["files"]["conversion"]["name"],
                                 "Resonance-Marian-EN-UK-Conversion-Qualification.json")
                for key, (name, size, sha256) in reader.EXPECTED[engine].items():
                    self.assertEqual((value["files"][key]["name"], value["files"][key]["bytes"],
                                      value["files"][key]["sha256"]), (name, size, sha256))
                for mutation in ("size", "name", "digest", "id", "repository", "release", "tree"):
                    bad = json.loads(json.dumps(value))
                    if mutation == "size":
                        bad["files"]["archive"]["bytes"] += 1
                    elif mutation == "name":
                        bad["files"]["archive"]["name"] = "../owner.zip"
                    elif mutation == "digest":
                        bad["files"]["archive"]["sha256"] = "B" * 64
                    elif mutation == "id":
                        bad["files"]["archive"]["id"] = bad["files"]["conversion"]["id"]
                    elif mutation == "repository":
                        bad["repository"] = "another/repository"
                    elif mutation == "tree":
                        bad["application_tree"] = "0" * 40
                    else:
                        bad["release"]["asset_count"] -= 1
                    path.write_bytes(reader.encoded(bad))
                    with self.subTest(mutation=mutation), self.assertRaisesRegex(ValueError, "contract_identity"):
                        reader.contract(root, engine)

    def test_foreign_donor_or_tree_is_refused_after_test_only_hash_admission(self):
        engine = ENGINE
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with admitted_fixture(root) as (value, path):
                for field, replacement in (("application_commit", "0" * 40),
                                           ("application_tree", "0" * 40),
                                           ("repository", "another/repository"), ("schema", 1)):
                    bad = {**value, field: replacement}
                    raw = reader.encoded(bad)
                    path.write_bytes(raw)
                    with self.subTest(field=field), patch.dict(reader.CONTRACT_SHA256,
                            {engine: hashlib.sha256(raw).hexdigest()}):
                        with self.assertRaisesRegex(ValueError, "input_contract"):
                            reader.contract(root, engine)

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

    def test_exact_two_asset_semantics_reject_malformed_fixed_rows(self):
        engine = ENGINE
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with admitted_fixture(root) as (value, path):
                for mutation, code in (("size", "input_asset"), ("name", "input_asset"),
                                       ("sha256", "input_asset"), ("duplicate_id", "input_asset"),
                                       ("boolean_id", "input_asset"), ("missing", "input_set"),
                                       ("producer_manifest", "input_set"), ("asset_count", "input_release")):
                    bad = json.loads(json.dumps(value))
                    if mutation == "size":
                        bad["files"]["archive"]["bytes"] += 1
                    elif mutation == "name":
                        bad["files"]["archive"]["name"] = "../owner.zip"
                    elif mutation == "sha256":
                        bad["files"]["archive"]["sha256"] = "0" * 64
                    elif mutation == "duplicate_id":
                        bad["files"]["conversion"]["id"] = bad["files"]["archive"]["id"]
                    elif mutation == "boolean_id":
                        bad["files"]["archive"]["id"] = True
                    elif mutation == "missing":
                        del bad["files"]["conversion"]
                    elif mutation == "producer_manifest":
                        bad["files"]["producer_manifest"] = {
                            **bad["files"]["conversion"], "id": 999999999, "name": "private-upload-manifest.json"}
                    else:
                        bad["release"]["asset_count"] += 1
                    raw = reader.encoded(bad)
                    path.write_bytes(raw)
                    with self.subTest(mutation=mutation), patch.dict(reader.CONTRACT_SHA256,
                            {engine: hashlib.sha256(raw).hexdigest()}):
                        with self.assertRaisesRegex(ValueError, code):
                            reader.contract(root, engine)

    def test_guard_requires_both_assets_without_extra_producer_manifest(self):
        value, _ = fixture()
        release = {"id": value["release"]["id"], "draft": True, "published_at": None,
                   "tag_name": value["release"]["tag"],
                   "target_commitish": value["release"]["container_commit"],
                   "assets": [remote(item) for item in value["files"].values()]}
        hidden = []
        api = SimpleNamespace(get=lambda _suffix: release, hidden=lambda suffix: hidden.append(suffix))
        reader.guard(api, publisher, value)
        self.assertEqual(hidden, ["/releases/" + str(value["release"]["id"])])
        for mutation in ("missing", "extra", "replaced_digest", "replaced_id"):
            changed = json.loads(json.dumps(release))
            if mutation == "missing":
                changed["assets"].pop()
            elif mutation == "extra":
                changed["assets"].append({"id": 999999999, "name": "private-upload-manifest.json"})
            elif mutation == "replaced_digest":
                changed["assets"][0]["digest"] = "sha256:" + "0" * 64
            else:
                changed["assets"][0]["id"] = 999999999
            api.get = lambda _suffix, changed=changed: changed
            with self.subTest(mutation=mutation), self.assertRaises(
                    publisher.DeliveryError if mutation == "replaced_digest" else ValueError):
                reader.guard(api, publisher, value)

    def test_unbound_contract_or_asset_identity_never_admits_test_fixture(self):
        value, _ = fixture()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / reader.CONTRACT_PATHS[ENGINE]
            path.parent.mkdir(parents=True)
            raw = reader.encoded(value)
            path.write_bytes(raw)
            with patch.dict(reader.CONTRACT_SHA256,
                    {ENGINE: "<FINAL_PRIVATE_CONTRACT_SHA256_NOT_YET_AVAILABLE>"}):
                with self.assertRaisesRegex(ValueError, "contract_identity"):
                    reader.contract(root, ENGINE)
            unbound = {key: (row["name"], None, "<UNBOUND>") for key, row in value["files"].items()}
            with patch.dict(reader.CONTRACT_SHA256, {ENGINE: hashlib.sha256(raw).hexdigest()}), patch.dict(
                    reader.EXPECTED, {ENGINE: unbound}):
                with self.assertRaisesRegex(ValueError, "input_asset"):
                    reader.contract(root, ENGINE)



if __name__ == "__main__":
    unittest.main()
