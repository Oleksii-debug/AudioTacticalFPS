"""Real sealed synthetic deliveries and simulated GitHub transport, never publication."""
import copy
from contextlib import nullcontext
import hashlib
import importlib.util
import io
import json
from pathlib import Path
from types import SimpleNamespace
import urllib.error
import urllib.parse
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


subject = load(ROOT / "packaging/retain_owner_draft.py", "owner_draft_under_test")
fixtures = load(ROOT / "tests/packaging/test_res10_core_delivery.py", "owner_draft_fixtures")
prepared = fixtures.prepared
BASE = "b" * 40


@pytest.fixture
def package(prepared):
    bundle, evidence, commit, output = prepared
    # The canonical core fixture models CRLF evidence. Make its owned core the
    # exact observed input, as the real owner workflow's bind-core already does.
    for name in fixtures.package.CORE_METADATA:
        (bundle / name).write_bytes((evidence / name).read_bytes())
    (bundle / "bundle-manifest.json").write_bytes((evidence / "core-bundle-manifest.json").read_bytes())
    fixtures.core.deliver_core(bundle, evidence, commit, output)
    return SimpleNamespace(bundle=bundle, output=output, source=commit)


class Server:
    def __init__(self, change=None):
        self.change = change
        self.calls, self.uploaded = [], {}
        self.release = None

    def request(self, method, url, **options):
        self.calls.append((method, url, copy.deepcopy(options.get("payload"))))
        if url == subject.API:
            return {"full_name": subject.REPOSITORY, "default_branch": "carr-library"}
        if url == subject.API + "/commits/carr-library":
            return {"sha": BASE}
        if "/git/ref/tags/" in url:
            return {"ref": "existing-owner-tag"} if self.change == "existing-tag" else None
        if method == "POST" and url == subject.API + "/releases":
            payload = options["payload"]
            self.release = {**payload, "id": 61, "assets": [], "published_at": None,
                            "html_url": "https://github.com/" + subject.REPOSITORY + "/releases/tag/untagged-owner",
                            "upload_url": subject.UPLOADS + "/releases/61/assets{?name,label}"}
            if self.change == "published":
                self.release["draft"] = False
            if self.change == "numeric-draft":
                self.release["draft"] = 1
            if self.change == "wrong-base":
                self.release["target_commitish"] = "c" * 40
            if self.change == "foreign-upload":
                self.release["upload_url"] = "https://uploads.github.com.evil.example/private"
            return copy.deepcopy(self.release)
        if method == "POST" and url.startswith(subject.UPLOADS + "/"):
            name, = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["name"]
            body = options["stream"].read()
            assert len(body) == options["size"]
            self.uploaded[name] = body
            record = {"id": 100 + len(self.uploaded), "name": name, "state": "uploaded",
                      "size": len(body), "digest": "sha256:" + hashlib.sha256(body).hexdigest()}
            if self.change == "wrong-digest":
                record["digest"] = "sha256:" + "0" * 64
            if self.change == "wrong-size":
                record["size"] += 1
            self.release["assets"].append(record)
            return copy.deepcopy(record)
        if method == "GET" and url == subject.API + "/releases/61":
            if self.change == "published-after-upload" and len(self.uploaded) == 5:
                self.release["draft"] = False
                self.release["published_at"] = "unexpected external publication"
            return copy.deepcopy(self.release)
        raise AssertionError("Unexpected network operation: " + method + " " + url)


def retain(package, server, **options):
    return subject.retain(package.bundle, package.output, package.source, "12345", "2", server, **options)


def test_exact_five_assets_and_actual_source_remain_separate_from_container_base(package):
    (package.output / "private-audio-must-not-upload.wav").write_bytes(b"PRIVATE INERT SENTINEL")
    (package.output / "private-native.dll").write_bytes(b"PRIVATE INERT SENTINEL")
    server = Server()
    report = retain(package, server)
    assert report["status"] == "DRAFT_RETAINED" and report["draft"] is True
    assert report["artifact_source_commit"] == package.source
    assert report["container_base_commit"] == BASE and BASE != package.source
    assert report["generated_source_archives_are_candidate"] is False
    expected = {
        "Resonance-Windows-" + package.source[:12] + ".zip",
        "Universal-Research-Library-Application-" + package.source[:12] + ".zip",
        "Universal-Research-Library-Sources-" + package.source[:12] + ".zip",
        "delivery-verification.json", "START_HERE_UK.txt",
    }
    assert set(server.uploaded) == expected
    for name, body in server.uploaded.items():
        assert body == (package.output / name).read_bytes()
    created, = [row[2] for row in server.calls if row[:2] == ("POST", subject.API + "/releases")]
    assert created["draft"] is True and created["make_latest"] == "false"
    assert created["target_commitish"] == BASE
    assert "artifact_source_commit: " + package.source in created["body"]
    assert "container_base_commit: " + BASE in created["body"]
    assert "GitHub-generated Source code archives do not represent this candidate" in created["body"]
    assert created["tag_name"] == "resonance-owner-delivery-12345-2"
    assert all(method in {"GET", "POST"} for method, _, _ in server.calls)
    assert server.calls[-1][:2] == ("GET", subject.API + "/releases/61")
    assert len(report["qualification_sha256"]) == 5
    combined = report["single_download_asset"]
    assert combined == "Resonance-Windows-" + package.source[:12] + ".zip"
    assert report["combined_archive"]["sha256"] == hashlib.sha256(server.uploaded[combined]).hexdigest()


@pytest.mark.parametrize("change", [
    "application", "sources", "metadata", "instructions", "binding", "failed-qualified-gate",
    "native-claim", "audio-claim",
])
def test_changed_or_unqualified_inputs_refuse_before_any_network(package, change):
    if change in {"application", "sources"}:
        name = "Application" if change == "application" else "Sources"
        path, = package.output.glob("*-" + name + "-*.zip")
        path.write_bytes(path.read_bytes() + b"unsealed tail")
    elif change in {"metadata", "instructions"}:
        path = package.output / ("delivery-verification.json" if change == "metadata" else "START_HERE_UK.txt")
        path.write_bytes(path.read_bytes() + b"UNREVIEWED CONTENT")
    elif change == "binding":
        path = package.output / "core-installation-binding.json"
        value = json.loads(path.read_bytes())
        value["source_commit"] = "0" * 40
        path.write_bytes(fixtures.encoded(value))
    elif change == "failed-qualified-gate":
        path = package.output / "windows-qualification.json"
        value = json.loads(path.read_bytes())
        value["production_native_checks"] = "FAIL"
        path.write_bytes(fixtures.encoded(value))
    else:
        path = package.bundle / "bundle-manifest.json"
        value = json.loads(path.read_bytes())
        value["bundled_native_runtime" if change == "native-claim" else "bundled_audio_runtime"] = True
        path.write_bytes(fixtures.encoded(value))
    server = Server()
    with pytest.raises((ValueError, OSError, subject.RetentionError)):
        retain(package, server)
    assert server.calls == []
    assert package.bundle.is_dir() and package.output.is_dir()


@pytest.mark.parametrize("change", [
    "existing-tag", "published", "numeric-draft", "wrong-base", "foreign-upload",
    "wrong-digest", "wrong-size", "published-after-upload",
])
def test_server_changes_never_produce_a_retained_draft_claim(package, change):
    server = Server(change)
    with pytest.raises(subject.RetentionError):
        retain(package, server)
    assert all(method not in {"PATCH", "PUT", "DELETE"} for method, _, _ in server.calls)
    if change in {"existing-tag", "published", "numeric-draft", "wrong-base", "foreign-upload"}:
        assert not server.uploaded
    if change == "existing-tag":
        assert not any(method == "POST" for method, _, _ in server.calls)


@pytest.mark.parametrize("url", [
    "http://api.github.com/repos/Oleksii-debug/AudioTacticalFPS/releases",
    "https://api.github.com.evil.example/repos/Oleksii-debug/AudioTacticalFPS/releases",
    "https://token@api.github.com/repos/Oleksii-debug/AudioTacticalFPS/releases",
    "https://api.github.com:443/repos/Oleksii-debug/AudioTacticalFPS/releases",
    "https://uploads.github.com/repos/another/repository/releases/1/assets",
    "https://api.github.com/repos/Oleksii-debug/AudioTacticalFPS/releases#fragment",
])
def test_authenticated_transport_refuses_foreign_or_ambiguous_endpoints(url):
    with pytest.raises(subject.RetentionError):
        subject.checked_url(url)


def test_redirect_never_forwards_authentication_or_exposes_signed_location():
    with pytest.raises(subject.RetentionError) as error:
        subject.NoRedirect().redirect_request(None, None, 302, "redirect", {},
                                              "https://outside.invalid/?signature=SECRET")
    assert "SECRET" not in str(error.value)


def test_http_failures_redact_tokens_and_response_bodies(monkeypatch, tmp_path):
    secret = "TOKEN_MUST_NOT_APPEAR"
    keylog = tmp_path / "tls-secret.txt"
    monkeypatch.setenv("SSLKEYLOGFILE", str(keylog))
    client = subject.GitHub(secret)
    def fail(*args, **kwargs):
        raise urllib.error.HTTPError(subject.API, 403, secret, {}, io.BytesIO(secret.encode()))
    client.opener = SimpleNamespace(open=fail)
    with pytest.raises(subject.RetentionError) as error:
        client.request("GET", subject.API)
    assert "403" in str(error.value) and secret not in str(error.value)
    assert not keylog.exists()


def test_repository_guard_precedes_archive_read_and_network(package):
    server = Server()
    with pytest.raises(subject.RetentionError):
        retain(package, server, repository="another/repository")
    assert not server.calls


def test_different_artifact_source_refuses_without_using_container_base_as_substitute(package):
    server = Server()
    with pytest.raises((ValueError, subject.RetentionError)):
        subject.retain(package.bundle, package.output, BASE, "12345", "2", server)
    assert not server.calls


def test_single_download_preserves_every_original_member_and_manifest_byte(package, tmp_path):
    application, = package.output.glob("*-Application-*.zip")
    sources, = package.output.glob("*-Sources-*.zip")
    originals = {path: path.read_bytes() for path in (application, sources)}
    expected = {}
    for path in originals:
        with ZipFile(path) as archive:
            expected.update({name: archive.read(name) for name in archive.namelist()})
    output = tmp_path / "one-extraction.zip"
    raw = (package.bundle / "bundle-manifest.json").read_bytes()
    result = subject.combine_union(application, sources, raw, package.source, output)
    with ZipFile(output) as archive:
        assert set(archive.namelist()) == set(expected)
        assert len(archive.infolist()) == len(expected)
        assert {name: archive.read(name) for name in archive.namelist()} == expected
        assert archive.read(subject.delivery.PREFIX + "bundle-manifest.json") == raw
        assert all(name.startswith(subject.delivery.PREFIX) for name in archive.namelist())
    assert all(path.read_bytes() == data for path, data in originals.items())
    assert result["manifest_sha256"] == hashlib.sha256(raw).hexdigest()
    assert result["sha256"] == hashlib.sha256(output.read_bytes()).hexdigest()


@pytest.mark.parametrize("damage", ["duplicate", "alias", "size-budget"])
def test_single_download_rejects_invalid_union_before_creating_output(package, tmp_path, monkeypatch, damage):
    application, = package.output.glob("*-Application-*.zip")
    sources, = package.output.glob("*-Sources-*.zip")
    if damage == "size-budget":
        monkeypatch.setattr(subject, "MAX_ASSET", 1)
    else:
        with ZipFile(sources, "a") as archive:
            name = subject.delivery.PREFIX + subject.delivery.SOURCES
            if damage == "alias":
                name = name.replace("Universal-Research-Library", "universal-research-library")
            context = pytest.warns(UserWarning) if damage == "duplicate" else nullcontext()
            with context:
                archive.writestr(name, b"UNREVIEWED DUPLICATE OR ALIAS")
    output = tmp_path / "must-not-exist.zip"
    with pytest.raises((ValueError, subject.RetentionError)):
        subject.combine_union(application, sources, (package.bundle / "bundle-manifest.json").read_bytes(),
                              package.source, output)
    assert not output.exists()
