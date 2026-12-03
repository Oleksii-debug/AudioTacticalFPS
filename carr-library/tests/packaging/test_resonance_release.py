"""Synthetic release boundary tests. No GitHub writes or executable payloads."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("release_publisher_test",
                                              ROOT / "packaging/publish_resonance_release.py")
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)
COMMIT = "a" * 40


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def asset(raw):
    return dict(data=raw, size=len(raw), sha256=sha(raw), content_type="application/octet-stream")


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    online = publisher.product.common.module("online_setup")
    delivery = publisher.product.common.module("create_delivery")
    root, evidence = tmp_path / "online", tmp_path / "evidence"
    kit = root / "extracted/Universal-Research-Library"
    kit.mkdir(parents=True)
    evidence.mkdir()
    contents = {
        "Install.cmd": b"@echo synthetic\n", "online_setup.py": b"# Never executed.\n",
        "START_HERE_UK.txt": "Розпакуйте ZIP та відкрийте Install.cmd.\n".encode(),
        "support/prepare_windows_ocr.py": b"# Synthetic, never executed.\n",
        "support/windows-ocr.lock.json": b'{"fixture":true}\n',
        "payload/install_windows.py": b"# Synthetic payload, never imported.\n",
        "payload/Install.cmd": b"@echo synthetic\n",
        "payload/ResearchLibrary.exe": b"MZ\0synthetic first-party executable",
        "payload/tools/native-setup/setup_local_native.py": b"# Synthetic, never imported.\n",
        "payload/wheelhouse/universal_research_library-1.0-py3-none-any.whl": b"PK\0synthetic own wheel",
    }
    python = dict(url="https://github.com/astral-sh/python-build-standalone/releases/download/fixed/python.tar.gz",
                  size=10, sha256="b" * 64)
    contents["payload/python-provenance.json"] = online.encoded({"download": python})
    files = {name[len("payload/"):]: sha(raw) for name, raw in contents.items() if name.startswith("payload/")}
    files["runtime/python.exe"] = "b" * 64
    files["ocr/tesseract.exe"] = "c" * 64
    wheels = []
    for index in range(55):
        name = "fixture" + str(index) + "-1.0-py3-none-any.whl"
        full = "wheelhouse/" + name
        files[full] = "d" * 64
        wheels.append(dict(filename=full, url="https://files.pythonhosted.org/packages/" + name,
                           size=10, sha256="d" * 64))
    manifest = dict(schema=1, target="Windows x64 / CPython 3.11", source_commit=COMMIT,
                    bundled_python=True, bundled_ocr=True, bundled_launcher=True,
                    bundled_native_runtime=False, bundled_audio_runtime=False, bundled_model=False,
                    files=files)
    raw = online.encoded(manifest)
    contents["payload/bundle-manifest.json"] = raw
    for name, data in contents.items():
        path = kit / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    descriptor = dict(schema=1, target="Windows x64 / CPython 3.11", source_commit=COMMIT,
                      manifest_sha256=sha(raw), python=python, wheels=wheels,
                      files={name: dict(size=len(data), sha256=sha(data)) for name, data in contents.items()})
    descriptor_raw = online.encoded(descriptor)
    (kit / "online-kit.json").write_bytes(descriptor_raw)
    inventory = {name: sha(data) for name, data in contents.items()}
    inventory["online-kit.json"] = sha(descriptor_raw)
    name = "Resonance-Windows-Online-Setup-" + COMMIT[:12] + ".zip"
    delivery._write_archive(root / name, kit, set(inventory), inventory, b"", lambda: False)
    archive = delivery._verify_archive(root / name,
        {delivery.PREFIX + key: value for key, value in inventory.items()}, lambda: False)
    archive.pop("_verified_stamp")
    archive["name"] = name
    (root / "SHA256SUMS.txt").write_text(archive["sha256"] + "  " + name + "\n", encoding="ascii")
    (evidence / "bundle-manifest.json").write_bytes(raw)
    receipt = dict(schema=1, status="PASS", platform="win32", source_commit=COMMIT,
                   manifest_sha256=sha(raw), dependency_count=55, online_installer_archive=archive,
                   **{gate: "PASS" for gate in publisher.product.GATES})
    (evidence / "qualification.json").write_bytes(online.encoded(receipt))
    monkeypatch.setattr(publisher.product.common, "source", lambda commit: None)
    return SimpleNamespace(root=root, evidence=evidence, kit=kit, receipt=receipt, archive=root / name)


def test_exact_qualified_kit_produces_only_four_public_assets(prepared):
    assets = publisher.prepare(prepared.root, prepared.evidence, COMMIT)
    assert set(assets) == {prepared.archive.name, "SHA256SUMS.txt", "qualification.json", "START_HERE_UK.txt"}
    assert assets[prepared.archive.name]["data"] == prepared.archive.read_bytes()
    assert len(assets["SHA256SUMS.txt"]["data"].splitlines()) == 3


@pytest.mark.parametrize("change", ["gate", "commit", "zip", "checksum"])
def test_failed_identity_or_gate_prevents_preparation(prepared, change):
    if change == "gate":
        prepared.receipt["installed_nvda"] = "NOT_RUN"
    elif change == "commit":
        prepared.receipt["source_commit"] = "e" * 40
    elif change == "zip":
        prepared.archive.write_bytes(prepared.archive.read_bytes() + b"unqualified suffix")
    else:
        (prepared.root / "SHA256SUMS.txt").write_text("wrong\n")
    (prepared.evidence / "qualification.json").write_text(json.dumps(prepared.receipt), encoding="utf-8")
    with pytest.raises(ValueError):
        publisher.prepare(prepared.root, prepared.evidence, COMMIT)


class FakeGitHub:
    def __init__(self, *, tag=False, draft=False, bad_digest=False, denied=False, moved=False):
        self.ref = {"ref": "refs/tags/resonance-windows-" + COMMIT[:12],
                    "object": {"type": "commit", "sha": COMMIT}} if tag else None
        self.existing_draft, self.bad_digest, self.denied, self.moved = draft, bad_digest, denied, moved
        self.events, self.assets = [], []
        self.release = None
        self.ref_reads = 0

    def json(self, method, path, payload=None, *, anonymous=False, missing_ok=False):
        self.events.append((method, path, copy.deepcopy(payload), anonymous))
        prefix = "/repos/" + publisher.REPOSITORY
        if path == prefix:
            return dict(full_name=publisher.REPOSITORY, private=False, archived=False)
        if "/git/commits/" in path:
            return {"sha": COMMIT}
        if "/git/ref/tags/" in path:
            self.ref_reads += 1
            if self.moved and self.ref_reads > 1:
                return {"object": {"type": "commit", "sha": "f" * 40}}
            return self.ref
        if method == "GET" and "/releases?per_page=" in path:
            return [{"tag_name": "resonance-windows-" + COMMIT[:12]}] if self.existing_draft else []
        if method == "POST" and path.endswith("/git/refs"):
            if self.denied:
                raise publisher.GitHubError(method, path, 403)
            self.ref = {"ref": payload["ref"], "object": {"type": "commit", "sha": payload["sha"]}}
            return copy.deepcopy(self.ref)
        if method == "POST" and path.endswith("/releases"):
            self.release = dict(id=10, tag_name=payload["tag_name"], target_commitish="main",
                                draft=True, prerelease=False, assets=[],
                                upload_url="https://uploads.github.com" + prefix + "/releases/10/assets{?name,label}")
            return copy.deepcopy(self.release)
        if "/releases/assets/" in path:
            return copy.deepcopy(next(a for a in self.assets if a["id"] == int(path.rsplit("/", 1)[-1])))
        if path.endswith("/assets?per_page=100"):
            return copy.deepcopy(self.assets)
        if method == "PATCH":
            assert payload == {"draft": False, "make_latest": "false"}
            assert len(self.assets) == 4
            self.release["draft"] = False
        return dict(self.release, assets=copy.deepcopy(self.assets))

    def upload(self, url, name, value):
        self.events.append(("UPLOAD", name, None, False))
        item = dict(id=len(self.assets) + 1, name=name, state="uploaded", size=value["size"],
                    digest="sha256:" + ("0" * 64 if self.bad_digest else value["sha256"]),
                    browser_download_url="https://github.com/" + publisher.REPOSITORY
                    + "/releases/download/resonance-windows-" + COMMIT[:12] + "/" + name)
        self.assets.append(item)
        return copy.deepcopy(item)

    def public_download(self, url, value):
        assert self.release["draft"] is False
        self.events.append(("PUBLIC_DOWNLOAD", url, None, True))


@pytest.fixture
def assets():
    return {"installer.zip": asset(b"synthetic first-party ZIP"), "SHA256SUMS.txt": asset(b"sha"),
            "qualification.json": asset(b'{"synthetic":true}'), "START_HERE_UK.txt": asset(b"guide")}


def test_publishes_only_after_all_remote_asset_hashes_and_tag_are_verified(assets):
    client, progress = FakeGitHub(), {}
    result = publisher._publish(client, COMMIT, assets, progress)
    patch = next(i for i, event in enumerate(client.events) if event[0] == "PATCH")
    assert len([e for e in client.events[:patch] if e[0] == "UPLOAD"]) == 4
    assert len([e for e in client.events[:patch] if "/releases/assets/" in e[1]]) == 4
    assert len([e for e in client.events if e[0] == "PUBLIC_DOWNLOAD"]) == 4
    assert result["status"] == "PUBLISHED" and result["source_commit"] == COMMIT
    assert any(e[0] == "GET" and e[3] for e in client.events[patch:])
    assert not any(e[0] == "DELETE" for e in client.events)


@pytest.mark.parametrize("options", [{"tag": True}, {"draft": True}])
def test_existing_tag_or_draft_is_preserved_without_any_write(assets, options):
    client = FakeGitHub(**options)
    with pytest.raises(ValueError):
        publisher._publish(client, COMMIT, assets, {})
    assert all(event[0] == "GET" for event in client.events)


@pytest.mark.parametrize("options", [{"bad_digest": True}, {"moved": True}])
def test_changed_remote_asset_or_tag_never_publishes_the_draft(assets, options):
    client = FakeGitHub(**options)
    with pytest.raises(ValueError):
        publisher._publish(client, COMMIT, assets, {})
    assert client.release["draft"] is True
    assert not any(event[0] in ("PATCH", "DELETE", "PUBLIC_DOWNLOAD") for event in client.events)


def test_permission_denial_is_explicit_and_never_retried_or_bypassed(assets):
    client = FakeGitHub(denied=True)
    with pytest.raises(publisher.GitHubError, match="No bypass was attempted") as caught:
        publisher._publish(client, COMMIT, assets, {})
    assert caught.value.status == 403
    assert len([e for e in client.events if e[0] != "GET"]) == 1
    assert client.release is None


def test_authenticated_api_refuses_redirect_or_foreign_origin_before_network():
    client = publisher.GitHub("public-synthetic-test-token")
    client.transport = SimpleNamespace(open=lambda *a, **k: pytest.fail("No network call is permitted."))
    with pytest.raises(ValueError):
        client._json_request("POST", "https://uploads.github.com.evil.invalid/asset", body=b"public")
    assert publisher.NoRedirect().redirect_request(None, None, 302, "", {}, "https://elsewhere.invalid") is None


def test_failed_publication_never_writes_a_success_result_file(tmp_path, monkeypatch, assets, capsys):
    report = tmp_path / "release-result.json"
    monkeypatch.setattr(publisher, "prepare", lambda *args: assets)
    monkeypatch.setattr(publisher, "GitHub", lambda token: FakeGitHub(denied=True))
    monkeypatch.setenv("RESONANCE_TEST_RELEASE_TOKEN", "public-synthetic-test-token")
    result = publisher.main(["--online-delivery", str(tmp_path), "--evidence", str(tmp_path),
                             "--source-commit", COMMIT, "--token-env", "RESONANCE_TEST_RELEASE_TOKEN",
                             "--delivery-mode", "github-release", "--report", str(report)])
    assert result == 1
    assert not report.exists()
    output = capsys.readouterr().out
    assert "403" in output and "No bypass was attempted" in output
    assert "public-synthetic-test-token" not in output


# Ordinary repository-content delivery is a separately selected operation.
import base64
import io
import publish_resonance_download as content_publisher

PUBLICATION_ID = "1" * 32
BASE_COMMIT = "b" * 40
ARTIFACT_COMMIT = "c" * 40


def test_git_hashes_match_independent_known_objects():
    assert content_publisher.object_hash("blob", b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"
    assert content_publisher.tree_hash({}) == "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
    # Exact GitHub tree d4e1b377 at source a7005bb, recorded independently.
    values = {
        "README.md": "070b7167e70a7d2d5b54ad97e84dc3441d3f394c",
        "build_launcher.py": "beb1c95f9ec999be261bda1c38593a4f849525d0",
        "build_msvc.ps1": "5e4cb7103b78797fd46c1b0092b3b1c2d71b351d",
        "launcher.c": "acf2d6722ec1a1d5e4e0c86fb688d8bf76787afd",
        "launcher.manifest": "cfaea634d9705ae75f23b9423350e051cce7b732",
        "launcher.rc": "7cf42ebb63320940ad33bda24747a292bd67ed63",
        "launcher_core.h": "eb0c1c8f88fd34d177a8001a45c125e7d565f667",
        "probe_installed_windows.py": "5f34976bad8376469decfc5cfc5a00c5f13eec9e",
        "probe_pe.py": "ca389c5a6289b7ad0e6e76c0f3330d6099402a8e",
        "probe_windows.py": "c488d59ea53d69781609b9f663960df38ec71bb7",
        "test_launcher_core.c": "c54b9c96092a94340cc1af92a84cbb39f6d13da5",
        "toolchain.lock.json": "75e7cc434ef2a50ab3f08fd1d0ab1a5b9eaedf91",
        "windows_child_probe.c": "0f8de73429fc29eee369023b41bd5aa5dd42a1f5",
        "windows_ci_steps.yml": "a2e2fad74517ed43523310f9acc97bdc6f1f8b6a",
    }
    assert content_publisher.tree_hash({
        name: dict(mode="100644", type="blob", sha=value) for name, value in values.items()
    }) == "d4e1b377786d30e5a37766c335f2d36bd46f3502"


@pytest.fixture
def content_assets():
    return {"Resonance-Windows-Online-Setup-" + COMMIT[:12] + ".zip": asset(b"synthetic first-party ZIP"),
            "SHA256SUMS.txt": asset(b"synthetic hashes"),
            "qualification.json": asset(b'{"synthetic":true}'), "START_HERE_UK.txt": asset(b"guide")}


class FakeContentGitHub(publisher.GitHub):
    """An object database with fault injection, never a network client."""
    def __init__(self, *, branch=False, path=False, bad_blob=False, bad_tree=False,
                 bad_parent=False, moved=False, denied=None, truncated=False, public_failure=False):
        self.events, self.trees, self.blobs = [], {}, {}
        self.branch_exists, self.bad_blob, self.bad_tree = branch, bad_blob, bad_tree
        self.bad_parent, self.moved, self.denied = bad_parent, moved, denied
        self.truncated, self.public_failure = truncated, public_failure
        self.branch = "resonance/downloads-" + COMMIT[:12] + "-" + PUBLICATION_ID
        self.folder = "downloads/resonance-windows/" + COMMIT + "/" + PUBLICATION_ID
        self.reference = None
        empty = self.save_tree({})
        base = self.insert(empty, [".github", "workflows", "ci.yml"], self.blob(b"existing workflow"))
        base = self.insert(base, ["README.md"], self.blob(b"existing readme"))
        base = self.insert(base, ["downloads", "previous", "guide.txt"], self.blob(b"previous artifact"))
        if path:
            base = self.insert(base, self.folder.split("/") + ["retained.txt"], self.blob(b"retained"))
        self.base_tree = base
        self.base_entries = copy.deepcopy(self.trees[base])
        self.commits = {
            BASE_COMMIT: dict(sha=BASE_COMMIT, tree={"sha": base}, parents=[{"sha": "d" * 40}]),
            COMMIT: dict(sha=COMMIT),
        }

    def blob(self, data):
        digest = content_publisher.object_hash("blob", data)
        self.blobs[digest] = data
        return dict(mode="100644", type="blob", sha=digest)

    def save_tree(self, entries):
        digest = content_publisher.tree_hash(entries)
        self.trees[digest] = copy.deepcopy(entries)
        return digest

    def insert(self, root, parts, entry):
        entries = copy.deepcopy(self.trees[root])
        if len(parts) == 1:
            entries[parts[0]] = copy.deepcopy(entry)
        else:
            old = entries.get(parts[0])
            subtree = old["sha"] if old else self.save_tree({})
            subtree = self.insert(subtree, parts[1:], entry)
            entries[parts[0]] = dict(mode="040000", type="tree", sha=subtree)
        return self.save_tree(entries)

    def json(self, method, path, payload=None, *, anonymous=False, missing_ok=False):
        self.events.append((method, path, copy.deepcopy(payload), anonymous))
        prefix = content_publisher.PREFIX
        if method == "POST" and ((self.denied == "blob" and path.endswith("/git/blobs"))
                                 or (self.denied == "ref" and path.endswith("/git/refs"))):
            raise publisher.GitHubError(method, path, 403)
        if path == prefix:
            return dict(full_name=publisher.REPOSITORY, private=False, archived=False, default_branch="main")
        if path == prefix + "/git/ref/heads/main":
            return dict(ref="refs/heads/main", object={"type": "commit", "sha": BASE_COMMIT})
        if path == prefix + "/git/ref/heads/" + self.branch:
            if self.reference:
                value = copy.deepcopy(self.reference)
                if self.moved:
                    value["object"]["sha"] = "e" * 40
                return value
            return {"ref": "existing"} if self.branch_exists else None
        if method == "GET" and "/git/commits/" in path:
            return copy.deepcopy(self.commits[path.rsplit("/", 1)[-1]])
        if method == "GET" and "/git/trees/" in path:
            digest = path.rsplit("/", 1)[-1]
            return dict(sha=digest, truncated=self.truncated,
                        tree=[dict(path=name, **entry) for name, entry in self.trees[digest].items()])
        if method == "POST" and path.endswith("/git/blobs"):
            assert payload["encoding"] == "base64"
            stored = self.blob(base64.b64decode(payload["content"], validate=True))
            return {"sha": "0" * 40 if self.bad_blob else stored["sha"]}
        if method == "POST" and path.endswith("/git/trees"):
            digest = payload["base_tree"]
            for entry in payload["tree"]:
                entry = dict(entry)
                parts = entry.pop("path").split("/")
                digest = self.insert(digest, parts, entry)
            if self.bad_tree:
                digest = self.insert(digest, [".github", "workflows", "ci.yml"],
                                     self.blob(b"unauthorized workflow change"))
            return {"sha": digest}
        if method == "POST" and path.endswith("/git/commits"):
            parents = ["e" * 40] if self.bad_parent else payload["parents"]
            value = dict(sha=ARTIFACT_COMMIT, tree={"sha": payload["tree"]},
                         parents=[{"sha": sha} for sha in parents])
            self.commits[ARTIFACT_COMMIT] = value
            return copy.deepcopy(value)
        if method == "POST" and path.endswith("/git/refs"):
            assert payload["ref"] == "refs/heads/" + self.branch
            assert payload["sha"] == ARTIFACT_COMMIT
            self.reference = dict(ref=payload["ref"], object={"type": "commit", "sha": payload["sha"]})
            return copy.deepcopy(self.reference)
        pytest.fail("Unexpected repository publication operation: " + method + " " + path)

    def public_download(self, url, value):
        self.events.append(("PUBLIC_DOWNLOAD", url, None, True))
        assert self.reference is not None
        assert "/" + ARTIFACT_COMMIT + "/" + self.folder + "/" in url
        if self.public_failure:
            raise publisher.GitHubError("GET", url, 404)
        assert any(data == value["data"] for data in self.blobs.values())


def test_content_publication_preserves_main_and_workflows_and_distinguishes_source(content_assets):
    client = FakeContentGitHub()
    result = content_publisher.publish(client, COMMIT, content_assets, {}, publication_id=PUBLICATION_ID)
    assert result["status"] == "PUBLISHED" and result["publication_mode"] == "repository-content"
    assert result["source_commit"] == COMMIT
    assert result["artifact_commit"] == ARTIFACT_COMMIT
    assert result["artifact_base_commit"] == BASE_COMMIT
    assert result["existing_main_tree_preserved"] == "PASS"
    assert "release_url" not in result
    tree = client.trees[result["artifact_tree"]]
    for name in (".github", "README.md"):
        assert tree[name] == client.base_entries[name]
    old_downloads = client.trees[client.base_entries["downloads"]["sha"]]
    new_downloads = client.trees[tree["downloads"]["sha"]]
    assert new_downloads["previous"] == old_downloads["previous"]
    assert client.commits[ARTIFACT_COMMIT]["parents"] == [{"sha": BASE_COMMIT}]
    assert len([e for e in client.events if e[0] == "PUBLIC_DOWNLOAD"]) == 4
    assert all(value["url"].startswith("https://raw.githubusercontent.com/"
               + publisher.REPOSITORY + "/" + ARTIFACT_COMMIT + "/") for value in result["assets"].values())
    assert all(value["git_blob"] == content_publisher.object_hash("blob", content_assets[name]["data"])
               for name, value in result["assets"].items())
    assert not any(e[0] in ("PATCH", "DELETE", "UPLOAD") or "/releases" in e[1] or "/tags/" in e[1]
                   for e in client.events)
    ref_writes = [e for e in client.events if e[0] == "POST" and e[1].endswith("/git/refs")]
    assert len(ref_writes) == 1 and ref_writes[0][2]["ref"] == "refs/heads/" + client.branch


@pytest.mark.parametrize("options", [{"branch": True}, {"path": True}, {"truncated": True}])
def test_content_existing_branch_path_or_incomplete_tree_stops_before_writes(content_assets, options):
    client = FakeContentGitHub(**options)
    with pytest.raises(ValueError):
        content_publisher.publish(client, COMMIT, content_assets, {}, publication_id=PUBLICATION_ID)
    assert all(event[0] == "GET" for event in client.events)


@pytest.mark.parametrize("options", [{"bad_blob": True}, {"bad_tree": True}, {"bad_parent": True}])
def test_content_wrong_blob_workflow_or_parent_never_creates_branch(content_assets, options):
    client = FakeContentGitHub(**options)
    with pytest.raises(ValueError):
        content_publisher.publish(client, COMMIT, content_assets, {}, publication_id=PUBLICATION_ID)
    assert client.reference is None
    assert not any(e[0] in ("PATCH", "DELETE", "PUBLIC_DOWNLOAD") for e in client.events)


@pytest.mark.parametrize("denied", ["blob", "ref"])
def test_content_permission_denial_never_retries_or_changes_modes(content_assets, denied):
    client = FakeContentGitHub(denied=denied)
    with pytest.raises(publisher.GitHubError) as caught:
        content_publisher.publish(client, COMMIT, content_assets, {}, publication_id=PUBLICATION_ID)
    assert caught.value.status == 403
    failed_path = "/git/blobs" if denied == "blob" else "/git/refs"
    assert len([e for e in client.events if e[0] == "POST" and e[1].endswith(failed_path)]) == 1
    assert not any(e[0] in ("PATCH", "DELETE") or "/releases" in e[1] for e in client.events)


def test_content_ref_replacement_prevents_public_success(content_assets):
    client, progress = FakeContentGitHub(moved=True), {}
    with pytest.raises(ValueError):
        content_publisher.publish(client, COMMIT, content_assets, progress, publication_id=PUBLICATION_ID)
    assert progress["status"] == "PUBLISHED_AWAITING_PUBLIC_VERIFICATION"
    assert not any(e[0] == "PUBLIC_DOWNLOAD" for e in client.events)


@pytest.mark.parametrize("change", ["extra", "name", "bytes", "limit"])
def test_content_asset_admission_rejects_unqualified_shape_before_api(content_assets, change):
    if change == "extra":
        content_assets["third-party.dll"] = asset(b"not allowed")
    elif change == "name":
        content_assets["wrong.zip"] = content_assets.pop(next(n for n in content_assets if n.endswith(".zip")))
    elif change == "bytes":
        content_assets["qualification.json"]["data"] += b"changed"
    else:
        content_assets["qualification.json"]["size"] = content_publisher.MAX_GIT_BLOB + 1
    client = FakeContentGitHub()
    with pytest.raises(ValueError):
        content_publisher.publish(client, COMMIT, content_assets, {}, publication_id=PUBLICATION_ID)
    assert client.events == []


@pytest.mark.parametrize("bad_bytes", [False, True])
def test_raw_download_is_anonymous_and_checks_actual_bytes(bad_bytes):
    client, requests = publisher.GitHub("public-synthetic-test-token"), []
    expected = asset(b"exact qualified bytes")
    class Response:
        def __init__(self, raw):
            self.stream = io.BytesIO(raw)
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def read1(self, size):
            return self.stream.read(size)
    def open_request(request, timeout):
        requests.append(request)
        return Response(b"wrong public bytes" if bad_bytes else expected["data"])
    client.transport = SimpleNamespace(open=open_request)
    url = "https://raw.githubusercontent.com/" + publisher.REPOSITORY + "/" + ARTIFACT_COMMIT + "/installer.zip"
    if bad_bytes:
        with pytest.raises(ValueError):
            client.public_download(url, expected)
    else:
        client.public_download(url, expected)
    assert len(requests) == 1
    assert all(key.casefold() != "authorization" for key, value in requests[0].header_items())


@pytest.mark.parametrize("public_failure", [False, True])
def test_source_defined_content_mode_never_calls_release_and_writes_only_verified_result(
        tmp_path, monkeypatch, content_assets, public_failure, capsys, public_clock):
    client = FakeContentGitHub(public_failure=public_failure)
    monkeypatch.setattr(publisher, "prepare", lambda *args: content_assets)
    monkeypatch.setattr(publisher, "GitHub", lambda token: client)
    monkeypatch.setattr(publisher, "_publish", lambda *args: pytest.fail("Release mode was not selected."))
    monkeypatch.setattr(content_publisher.uuid, "uuid4", lambda: SimpleNamespace(hex=PUBLICATION_ID))
    monkeypatch.setenv("RESONANCE_TEST_RELEASE_TOKEN", "public-synthetic-test-token")
    report = tmp_path / "publication-result.json"
    result = publisher.main(["--online-delivery", str(tmp_path), "--evidence", str(tmp_path),
                             "--source-commit", COMMIT, "--token-env", "RESONANCE_TEST_RELEASE_TOKEN",
                             "--report", str(report)])
    assert result == int(public_failure)
    assert report.exists() is not public_failure
    printed = json.loads(capsys.readouterr().out)
    assert printed["publication_mode"] == "repository-content"
    assert printed["source_commit"] == COMMIT and printed["artifact_commit"] == ARTIFACT_COMMIT
    assert printed["status"] == ("PUBLISHED_AWAITING_PUBLIC_VERIFICATION" if public_failure else "PUBLISHED")
    assert "public-synthetic-test-token" not in json.dumps(printed)
    assert len([e for e in client.events if e[0] == "POST" and e[1].endswith("/git/refs")]) == 1


def test_tree_hash_matches_real_git_mktree_for_unsorted_names_and_modes(tmp_path):
    import shutil
    import subprocess
    git = shutil.which("git")
    assert git is not None, "Git is required to verify the publication object encoding."
    repository = tmp_path / "object-oracle.git"
    subprocess.run([git, "init", "--bare", "--quiet", "--object-format=sha1", str(repository)],
                   check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    # Directory names sort as if followed by '/', which differs from ordinary
    # lexical ordering for pairs such as a.b, a/, a0. -z preserves raw names.
    entries = {
        "a0": dict(mode="100644", type="blob", sha="1" * 40),
        "é.txt": dict(mode="100755", type="blob", sha="2" * 40),
        "a": dict(mode="040000", type="tree", sha="3" * 40),
        "z-link": dict(mode="120000", type="blob", sha="4" * 40),
        "b": dict(mode="040000", type="tree", sha="5" * 40),
        "a.b": dict(mode="100644", type="blob", sha="6" * 40),
        "line\nbreak": dict(mode="100644", type="blob", sha="7" * 40),
        "b.c": dict(mode="100644", type="blob", sha="8" * 40),
        "gitlink": dict(mode="160000", type="commit", sha="9" * 40),
        ".github": dict(mode="040000", type="tree", sha="a" * 40),
    }
    encoded = b"".join((value["mode"] + " " + value["type"] + " " + value["sha"]
                        + "\t" + name).encode("utf-8") + b"\0"
                       for name, value in entries.items())
    process = subprocess.run([git, "--git-dir", str(repository), "mktree", "--missing", "-z"],
                              input=encoded, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert process.stdout.decode("ascii").strip() == content_publisher.tree_hash(entries)


@pytest.fixture
def public_clock(monkeypatch):
    clock = SimpleNamespace(now=0.0, sleeps=[])

    def sleep(seconds):
        assert 0 < seconds <= 8
        clock.sleeps.append(seconds)
        clock.now += seconds

    monkeypatch.setattr(publisher.time, "monotonic", lambda: clock.now)
    monkeypatch.setattr(publisher.time, "sleep", sleep)
    return clock


def test_content_propagation_retries_only_the_same_post_publication_anonymous_reads(
        content_assets, monkeypatch, public_clock):
    client = FakeContentGitHub()
    original_json, original_download = client.json, client.public_download
    reads = {}

    def transient_missing(key):
        reads[key] = reads.get(key, 0) + 1
        if reads[key] == 1:
            raise publisher.GitHubError("GET", key, 404)

    def json_read(method, path, payload=None, *, anonymous=False, missing_ok=False):
        value = original_json(method, path, payload, anonymous=anonymous, missing_ok=missing_ok)
        if anonymous:
            assert method == "GET" and payload is None and client.reference is not None
            transient_missing(path)
        return value

    def raw_read(url, expected):
        original_download(url, expected)
        transient_missing(url)

    monkeypatch.setattr(client, "json", json_read)
    monkeypatch.setattr(client, "public_download", raw_read)
    result = content_publisher.publish(client, COMMIT, content_assets, {}, publication_id=PUBLICATION_ID)
    assert result["status"] == "PUBLISHED"
    assert len(reads) == 6 and set(reads.values()) == {2}
    assert public_clock.sleeps == [2] * 6
    mutations = [event for event in client.events if event[0] == "POST"]
    assert len(mutations) == 7
    assert len([event for event in mutations if event[1].endswith("/git/refs")]) == 1
    assert not any(event[0] in ("PATCH", "DELETE") or "/releases" in event[1] for event in client.events)
    assert result["source_commit"] == COMMIT and result["artifact_commit"] == ARTIFACT_COMMIT


@pytest.mark.parametrize("status,expected_attempts", [(404, 5), (401, 1), (403, 1)])
def test_public_metadata_propagation_is_bounded_and_never_retries_denial(
        status, expected_attempts, public_clock):
    client, requests = publisher.GitHub("public-synthetic-test-token"), []
    path = content_publisher.PREFIX + "/git/commits/" + ARTIFACT_COMMIT

    def open_request(request, timeout):
        requests.append(request)
        raise publisher.urllib.error.HTTPError(request.full_url, status, "synthetic failure", {}, None)

    client.transport = SimpleNamespace(open=open_request)
    with pytest.raises(publisher.GitHubError) as caught:
        client.public_json(path)
    assert caught.value.method == "GET" and caught.value.status == status
    assert len(requests) == expected_attempts
    assert {request.full_url for request in requests} == {publisher.API + path}
    assert all(request.get_method() == "GET" and request.data is None for request in requests)
    assert all(key.casefold() != "authorization"
               for request in requests for key, value in request.header_items())
    assert public_clock.sleeps == ([2, 4, 8, 8] if status == 404 else [])


def test_public_propagation_deadline_stops_a_late_missing_response(public_clock):
    client, requests = publisher.GitHub("public-synthetic-test-token"), []
    path = content_publisher.PREFIX + "/git/commits/" + ARTIFACT_COMMIT

    def open_request(request, timeout):
        requests.append(request)
        public_clock.now += 31
        raise publisher.urllib.error.HTTPError(request.full_url, 404, "late synthetic failure", {}, None)

    client.transport = SimpleNamespace(open=open_request)
    with pytest.raises(publisher.GitHubError) as caught:
        client.public_json(path)
    assert caught.value.status == 404 and len(requests) == 1 and public_clock.sleeps == []


@pytest.mark.parametrize("outcome", ["exact", "changed", "denied", "foreign_redirect"])
def test_public_raw_propagation_keeps_exact_bytes_origins_and_anonymous_requests(outcome, public_clock):
    client, requests = publisher.GitHub("public-synthetic-test-token"), []
    expected = asset(b"exact qualified bytes")
    url = ("https://raw.githubusercontent.com/" + publisher.REPOSITORY + "/"
           + ARTIFACT_COMMIT + "/installer.zip")

    class Response:
        def __init__(self, raw):
            self.stream = io.BytesIO(raw)
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def read1(self, size):
            return self.stream.read(size)

    def open_request(request, timeout):
        requests.append(request)
        if outcome == "denied":
            raise publisher.urllib.error.HTTPError(request.full_url, 403, "denied", {}, None)
        if len(requests) == 1:
            raise publisher.urllib.error.HTTPError(request.full_url, 404, "not propagated", {}, None)
        if outcome == "foreign_redirect":
            raise publisher.urllib.error.HTTPError(
                request.full_url, 302, "foreign", {"Location": "https://elsewhere.invalid/installer.zip"}, None)
        raw = expected["data"] if outcome == "exact" else b"x" * expected["size"]
        return Response(raw)

    client.transport = SimpleNamespace(open=open_request)
    if outcome == "exact":
        client.verify_public_download(url, expected)
    elif outcome == "denied":
        with pytest.raises(publisher.GitHubError) as caught:
            client.verify_public_download(url, expected)
        assert caught.value.status == 403
    else:
        with pytest.raises(ValueError):
            client.verify_public_download(url, expected)
    assert len(requests) == (1 if outcome == "denied" else 2)
    assert {request.full_url for request in requests} == {url}
    assert all(request.get_method() == "GET" and request.data is None for request in requests)
    assert all(key.casefold() != "authorization"
               for request in requests for key, value in request.header_items())
    assert public_clock.sleeps == ([] if outcome == "denied" else [2])
