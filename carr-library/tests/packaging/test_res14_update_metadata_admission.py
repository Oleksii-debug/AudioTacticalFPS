"""Bound the real managed-target entry before staging or installer admission."""
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "res14_update_metadata", ROOT / "packaging/windows_installer/create_update_target.py")
target = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(target)
COMMIT = "a" * 40


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def metadata(extra):
    return json.dumps({"source_commit": COMMIT, "files": {}}).encode()[:-1] + b',"extra":' + extra + b"}"


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    root = tmp_path / "prepared"
    payload = root / "payload"
    payload.mkdir(parents=True)
    original = metadata(b'"valid"')
    (payload / "bundle-manifest.json").write_bytes(original)
    (root / "setup-build.json").write_text(json.dumps({
        "source_commit": COMMIT, "bundle_manifest_sha256": sha(original),
    }), encoding="utf-8")

    def forbidden(*args, **kwargs):
        pytest.fail("Malformed JSON reached downstream compiled-payload admission.")

    monkeypatch.setattr(target.builder.maintenance, "bundle", forbidden)
    return root


def replace_metadata(prepared, route, extra):
    manifest = prepared / "payload/bundle-manifest.json"
    receipt = prepared / "setup-build.json"
    if route == "manifest":
        manifest.write_bytes(metadata(extra))
        receipt.write_text(json.dumps({"source_commit": COMMIT,
                                      "bundle_manifest_sha256": sha(manifest.read_bytes())}), encoding="utf-8")
    else:
        raw = json.dumps({"source_commit": COMMIT,
                          "bundle_manifest_sha256": sha(manifest.read_bytes())}).encode()
        receipt.write_bytes(raw[:-1] + b',"extra":' + extra + b"}")


@pytest.mark.parametrize("route", ["receipt", "manifest"])
@pytest.mark.parametrize("value", [b"NaN", b"Infinity", b"-Infinity", b"1e309", b"-1e309"])
def test_nonfinite_metadata_never_reaches_payload_admission(prepared, tmp_path, route, value):
    replace_metadata(prepared, route, value)
    before = {p: p.read_bytes() for p in prepared.rglob("*") if p.is_file()}
    with pytest.raises(ValueError):
        target.create_update_target(prepared, COMMIT, tmp_path / "target")
    assert not (tmp_path / "target").exists()
    assert not list(tmp_path.glob(".carr-managed-target-*"))
    assert all(p.read_bytes() == raw for p, raw in before.items())


@pytest.mark.parametrize("route", ["receipt", "manifest"])
@pytest.mark.parametrize("kind", ["array", "object"])
@pytest.mark.parametrize("depth", [64, 65, 2000, 10000])
def test_nested_metadata_has_controlled_failure_before_staging(prepared, tmp_path, route, kind, depth):
    left, right = (b"[", b"]") if kind == "array" else (b'{"x":', b"}")
    replace_metadata(prepared, route, left * depth + b"null" + right * depth)
    with pytest.raises(ValueError, match="metadata nesting"):
        target.create_update_target(prepared, COMMIT, tmp_path / "target")
    assert not (tmp_path / "target").exists()
    assert not list(tmp_path.glob(".carr-managed-target-*"))
