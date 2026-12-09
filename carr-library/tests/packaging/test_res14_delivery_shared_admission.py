"""Delivery manifests and ZIP members share the trusted installer contract."""
import hashlib
import importlib.util
import json
from pathlib import Path
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("res14_delivery_shared", ROOT / "packaging/create_delivery.py")
delivery = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(delivery)
COMMIT = "a" * 40
DIGEST = "b" * 64


def manifest(*names):
    return {"schema": 1, "source_commit": COMMIT, "bundled_ocr": True,
            "files": dict.fromkeys((delivery.SOURCES, *names), DIGEST)}


def admit(value):
    return delivery._manifest(json.dumps(value).encode(), COMMIT)


@pytest.mark.parametrize("name", [
    "CONIN$", "conout$.txt", "data/CON .txt", "data/COM1 .txt",
    "data/LPT² .txt", "data/a\u0085b", "data/a\u009fb",
    "data/" + "a" * 241, "data/" + "😀" * 121,
    "data/" + "𐐀" * 121, "/".join(["a"] * 65),
    "/".join(["x" * 210] * 5), "/".join(["😀" * 103] * 5),
])
def test_manifest_rejects_noninstallable_paths(name):
    with pytest.raises(ValueError):
        admit(manifest(name))


@pytest.mark.parametrize("name", [
    "data/їжак.txt", "data/é.txt", "data/CONSOLE.txt",
    "data/" + "a" * 240, "data/" + "😀" * 120,
    "/".join(["a"] * 64), "/".join(["x" * 204] * 5),
    "/".join(["界" * 170] * 4),
])
def test_valid_path_contract_preserves_original_name(name):
    value = manifest(name)
    assert admit(value) == value


@pytest.mark.parametrize("name", ["bundle-manifest.json/x", "BUNDLE-MANIFEST.JSON/x",
                                  "bundle-manifest.json", "data/../x"])
def test_manifest_cannot_be_a_payload_or_parent(name):
    with pytest.raises(ValueError):
        admit(manifest(name))


@pytest.mark.parametrize("names", [("data/é/a", "data/e\u0301/b"), ("data/a", "data/A/b"),
                                    ("data/ї.txt", "data/і\u0308.txt")])
def test_prefix_aliases_remain_rejected(names):
    with pytest.raises(ValueError):
        admit(manifest(*names))


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e309", "-1e309"])
def test_nonfinite_metadata_rejected(number):
    raw = json.dumps(manifest()).encode()[:-1] + b',"extra":' + number.encode() + b"}"
    with pytest.raises(ValueError):
        delivery._manifest(raw, COMMIT)


@pytest.mark.parametrize("depth", [64, 65, 2000, 10000])
@pytest.mark.parametrize("kind", ["array", "object"])
def test_excessive_metadata_depth_has_controlled_error(depth, kind):
    left, right = (b"[", b"]") if kind == "array" else (b'{"x":', b"}")
    raw = json.dumps(manifest()).encode()[:-1] + b',"extra":' + left * depth + b"null" + right * depth + b"}"
    with pytest.raises(ValueError):
        delivery._manifest(raw, COMMIT)


def test_allowed_metadata_depth_and_finite_values():
    raw = json.dumps(manifest()).encode()[:-1] + b',"extra":' + b"[" * 63 + b"1.25" + b"]" * 63 + b"}"
    assert delivery._manifest(raw, COMMIT)["schema"] == 1


def test_duplicate_keys_keep_controlled_diagnostic():
    raw = json.dumps(manifest()).encode()[:-1] + b',"schema":1}'
    with pytest.raises(ValueError, match="Duplicate manifest"):
        delivery._manifest(raw, COMMIT)


def test_archive_prefix_does_not_consume_relative_path_budget(tmp_path):
    name = "/".join(["界" * 170] * 4)
    full = delivery.PREFIX + name
    assert len(name.encode()) <= 2048 < len(full.encode())
    assert admit(manifest(name))["files"][name] == DIGEST
    path = tmp_path / "long.zip"
    payload = b"synthetic"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(full, payload)
    result = delivery._verify_archive(path, {full: hashlib.sha256(payload).hexdigest()}, lambda: False)
    assert result["entries"] == 1


def test_archive_requires_canonical_product_prefix(tmp_path):
    path = tmp_path / "wrong.zip"
    payload = b"synthetic"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("other/name.txt", payload)
    with pytest.raises(ValueError):
        delivery._verify_archive(path, {"other/name.txt": hashlib.sha256(payload).hexdigest()}, lambda: False)


def test_managed_archive_root_requires_explicit_layout(tmp_path):
    path = tmp_path / "managed.zip"
    payloads = {"ResonanceSetup.exe": b"synthetic non-executable setup",
                "setup-build.json": b'{"synthetic":true}'}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as archive:
        for name, payload in payloads.items():
            archive.writestr(name, payload)
    expected = {name: hashlib.sha256(payload).hexdigest() for name, payload in payloads.items()}
    with pytest.raises(ValueError, match="prefix"):
        delivery._verify_archive(path, expected, lambda: False)
    result = delivery._verify_archive(path, expected, lambda: False, prefix="")
    assert result["entries"] == 2
    assert result["payload_bytes"] == sum(map(len, payloads.values()))
    assert result["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("name", ["../escape", "/absolute", "CONIN$", "data/CONOUT$.txt",
                                  "data/a\u0085b", "data/" + "😀" * 121])
def test_root_layout_retains_shared_path_admission(tmp_path, name):
    path = tmp_path / "unsafe-root.zip"
    payload = b"synthetic"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr(name, payload)
    with pytest.raises(ValueError):
        delivery._verify_archive(path, {name: hashlib.sha256(payload).hexdigest()},
                                 lambda: False, prefix="")


@pytest.mark.parametrize("prefix", ["other/", "../", "/", None, False])
def test_archive_layout_cannot_be_chosen_by_arbitrary_prefix(tmp_path, prefix):
    with pytest.raises(ValueError, match="prefix"):
        delivery._verify_archive(tmp_path / "not-opened.zip", {}, lambda: False, prefix=prefix)
