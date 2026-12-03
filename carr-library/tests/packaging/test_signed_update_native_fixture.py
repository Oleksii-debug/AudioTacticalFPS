"""Real synthetic TUF/TLS and file contracts; no Windows GUI execution claim."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import runpy
import socket
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "scripts/signed_update_native_fixture.py"
SPEC = importlib.util.spec_from_file_location("_native_signed_update_fixture", SOURCE)
FIXTURE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FIXTURE)
COMMIT, TREE = "1" * 40, "2" * 40


@pytest.fixture
def fixture(tmp_path):
    work = tmp_path / "synthetic fixture"
    state = FIXTURE.prepare(work, COMMIT, TREE, 18443)
    return work, state


def inert_bundle(tmp_path, fixture):
    """Actual checksum verifier over inert bytes; no executable is run."""
    from carr_library.native_checks import TARGET
    work, state = fixture
    root = tmp_path / "complete inert bundle"
    root.mkdir()
    wheel = "wheelhouse/universal_research_library-0.2.0-py3-none-any.whl"
    files = {
        "install.lock": b"# inert source fixture only\n",
        "install_windows.py": b"# inert; this file must never be executed\n",
        "Install.cmd": b"@exit /b 99\n",
        "ResearchLibrary.cmd": b"@exit /b 99\n",
        "CheckInstallation.cmd": b"@exit /b 99\n",
        "README.txt": b"Inert synthetic update fixture; no native runtime claim.\n",
        "runtime/python.exe": b"inert, not a PE executable",
        "runtime/Lib/test/package/__init__.py": b"",
        "native-runtime/native-manifest.json": b"{}\n",
        "native-runtime/bin/msvcp140.dll": b"inert first native file",
        "native-runtime/bin/msvcp140_1.dll": b"inert second native file",
        wheel: b"inert distribution, never installed",
        "updates/owner-source.json": (work / "owner-source.json").read_bytes(),
    }
    files["application-source.json"] = FIXTURE.encoded({
        "source_commit": COMMIT, "source_tree": TREE,
        "project_name": "universal-research-library", "project_version": "0.2.0",
        "wheel_sha256": sha256(files[wheel]).hexdigest(),
    })
    for name, raw in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    manifest = {
        "schema": 1, "target": TARGET, "source_commit": COMMIT, "source_tree": TREE,
        "bundled_python": True, "bundled_native_runtime": True,
        "bundled_model": False, "bundled_ocr": False,
        "files": {name: sha256(raw).hexdigest() for name, raw in files.items()},
    }
    (root / "bundle-manifest.json").write_bytes(FIXTURE.encoded(manifest))
    verifier = runpy.run_path(str(ROOT / "packaging/install_windows.py"))["verify"]
    verifier(root)
    return root, manifest, verifier


def test_synthetic_profile_is_explicit_and_prepare_never_opens_a_network_socket(tmp_path, monkeypatch):
    from carr_library.security.update_source import parse_owner_source
    monkeypatch.setattr(socket, "socket", lambda *_a, **_kw: pytest.fail("prepare contacted a server"))
    work = tmp_path / "fixture"
    state = FIXTURE.prepare(work, COMMIT, TREE, 18443)
    raw = (work / "owner-source.json").read_bytes()
    source = parse_owner_source(raw, expected_sha256=state["profile_sha256"], source_commit=COMMIT)
    assert source.product == FIXTURE.PRODUCT and source.channel == "synthetic"
    assert source.current_build == 1 and source.source_commit == COMMIT
    assert source.endpoint == "https://127.0.0.1:18443/updates/"
    assert FIXTURE.read_state(work) == state
    assert not (work / "target.json").exists()


def test_tls_root_has_only_the_actual_loopback_address_and_independent_der_identity(fixture):
    import ipaddress
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    work, state = fixture
    raw = (work / "tls.der").read_bytes()
    certificate = x509.load_der_x509_certificate(raw)
    assert sha256(raw).hexdigest() == state["tls_der_sha256"]
    assert certificate.fingerprint(hashes.SHA1()).hex().upper() == state["tls_thumbprint"]
    assert certificate.subject == certificate.issuer
    assert certificate.extensions.get_extension_for_class(x509.BasicConstraints).value.ca is True
    names = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert list(names) == [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    assert x509.load_pem_x509_certificate((work / "tls.pem").read_bytes()).public_bytes(
        serialization.Encoding.DER) == raw


@pytest.mark.parametrize("commit,tree,port", [
    ("short", TREE, 18443), (COMMIT, "short", 18443),
    (COMMIT, TREE, 0), (COMMIT, TREE, 65536), (COMMIT, TREE, True),
])
def test_invalid_fixture_identity_is_refused_before_any_directory_is_created(tmp_path, commit, tree, port):
    root = tmp_path / "absent"
    with pytest.raises(ValueError):
        FIXTURE.prepare(root, commit, tree, port)
    assert not root.exists()


def test_existing_fixture_directory_is_never_replaced(tmp_path):
    root = tmp_path / "existing"
    root.mkdir()
    marker = root / "keep"
    marker.write_bytes(b"owned elsewhere")
    with pytest.raises(FileExistsError):
        FIXTURE.prepare(root, COMMIT, TREE, 18443)
    assert {p.name for p in root.iterdir()} == {"keep"}
    assert marker.read_bytes() == b"owned elsewhere"


@pytest.mark.parametrize("name", [
    "owner-source.json", "repository/metadata/1.root.json", "tls.der", "tls.pem",
])
def test_changed_retained_fixture_authority_is_refused(fixture, name):
    work, _state = fixture
    path = work / name
    path.write_bytes(path.read_bytes() + b"changed")
    with pytest.raises((ValueError, TypeError)):
        FIXTURE.read_state(work)


def test_complete_archive_is_authenticated_by_real_tuf_and_preserves_all_original_files(tmp_path, fixture):
    from carr_library.security.update_source import parse_owner_source
    from carr_library.security.updates import LocalRepositoryClient
    work, state = fixture
    bundle, manifest, verifier = inert_bundle(tmp_path, fixture)
    before = {p.relative_to(bundle).as_posix(): p.read_bytes()
              for p in bundle.rglob("*") if p.is_file()}
    receipt = FIXTURE.publish(work, bundle, verifier)
    source = parse_owner_source((work / "owner-source.json").read_bytes(),
        expected_sha256=state["profile_sha256"], source_commit=COMMIT)
    client = LocalRepositoryClient(tmp_path / "cache", source.policy())
    review = client.check(work / "repository", FIXTURE.TARGET)
    assert (review.product, review.channel, review.source_commit, review.version, review.build) == (
        FIXTURE.PRODUCT, "synthetic", COMMIT, "0.2.0", 2)
    package = client.download(work / "repository", FIXTURE.TARGET,
        reviewed_sha256=review.sha256, reviewed_release=review)
    assert sha256(package.path.read_bytes()).hexdigest() == receipt["sha256"] == review.sha256
    with zipfile.ZipFile(package.path) as archive:
        assert len(archive.infolist()) == len(before)
        assert {row.filename for row in archive.infolist()} == set(before)
        assert {name: archive.read(name) for name in before} == before
    assert {p.relative_to(bundle).as_posix(): p.read_bytes()
            for p in bundle.rglob("*") if p.is_file()} == before
    assert receipt["status"] == "PREPARED_SYNTHETIC_FIXTURE"
    assert receipt["publisher"] == "SYNTHETIC_ONLY"
    assert receipt["manifest_sha256"] == sha256(before["bundle-manifest.json"]).hexdigest()


@pytest.mark.parametrize("damage", ("unlisted", "changed-file", "source", "profile"))
def test_damaged_complete_bundle_cannot_be_signed(tmp_path, fixture, damage):
    work, _state = fixture
    bundle, manifest, verifier = inert_bundle(tmp_path, fixture)
    if damage == "unlisted":
        (bundle / "unexpected.py").write_bytes(b"not in the seal")
    elif damage == "changed-file":
        (bundle / "runtime/python.exe").write_bytes(b"changed after sealing")
    elif damage == "source":
        manifest["source_commit"] = "9" * 40
        (bundle / "bundle-manifest.json").write_bytes(FIXTURE.encoded(manifest))
    else:
        (bundle / "updates/owner-source.json").write_bytes(b"{}")
        manifest["files"]["updates/owner-source.json"] = sha256(b"{}").hexdigest()
        (bundle / "bundle-manifest.json").write_bytes(FIXTURE.encoded(manifest))
    with pytest.raises(ValueError):
        FIXTURE.publish(work, bundle, verifier)
    assert not (work / "target.json").exists()
    assert not (work / "repository/metadata/timestamp.json").exists()


def test_changed_signing_key_cannot_replace_the_independent_bootstrap_authority(tmp_path, fixture):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from tuf.api.exceptions import UnsignedMetadataError
    work, state = fixture
    bundle, _manifest, verifier = inert_bundle(tmp_path, fixture)
    (work / "keys/targets.pem").write_bytes(Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()))
    with pytest.raises(UnsignedMetadataError):
        FIXTURE.publish(work, bundle, verifier)
    assert sha256((work / "repository/metadata/1.root.json").read_bytes()).hexdigest() == state["bootstrap_sha256"]
    assert not (work / "target.json").exists()
    assert not (work / "repository/metadata/timestamp.json").exists()


def test_existing_signed_target_and_receipt_are_never_overwritten(tmp_path, fixture):
    work, _state = fixture
    bundle, _manifest, verifier = inert_bundle(tmp_path, fixture)
    receipt = FIXTURE.publish(work, bundle, verifier)
    before = (work / "target.json").read_bytes()
    target = work / "repository/targets" / (receipt["sha256"] + ".release.zip")
    original = target.read_bytes()
    with pytest.raises(FileExistsError):
        FIXTURE.publish(work, bundle, verifier)
    assert (work / "target.json").read_bytes() == before and target.read_bytes() == original
