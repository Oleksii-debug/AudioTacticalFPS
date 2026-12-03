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
                             "--report", str(report)])
    assert result == 1
    assert not report.exists()
    output = capsys.readouterr().out
    assert "403" in output and "No bypass was attempted" in output
    assert "public-synthetic-test-token" not in output
