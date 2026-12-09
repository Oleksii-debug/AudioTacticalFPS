"""Fail closed at both transfer entrypoints, without changing local installation."""
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
COMMIT = "a" * 40


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


delivery = load("res14_transfer_rights_delivery", ROOT / "packaging/create_delivery.py")
target = load("res14_transfer_rights_target", ROOT / "packaging/windows_installer/create_update_target.py")


def sha(data):
    return hashlib.sha256(data).hexdigest()


CASES = [
    ({"bundled_native_runtime": value}, None)
    for value in (True, None, 0, 1, "", "false", [], {})
] + [
    ({}, "native-runtime/bin/msvcp140.dll"),
    ({"bundled_native_runtime": False}, "Native-Runtime/bin/msvcp140_1.dll"),
    ({"bundled_native_runtime": False, "public_distribution_clearance": True},
     "NATIVE-RUNTIME/LICENSE.TXT"),
    ({}, "native-runtime"),
    ({"bundled_native_runtime": True, "public_distribution_clearance": True}, None),
]


@pytest.mark.parametrize("fields,payload", CASES)
@pytest.mark.parametrize("route", ["delivery", "update"])
def test_supplement_cannot_enter_transfer(tmp_path, monkeypatch, fields, payload, route):
    _assert_transfer_refusal(tmp_path, monkeypatch, fields, payload, route,
                             "Supplemental native runtime distribution clearance")


def _assert_transfer_refusal(tmp_path, monkeypatch, fields, payload, route, message):
    prepared = tmp_path / "prepared"
    bundle = prepared / "payload"
    bundle.mkdir(parents=True)
    source = b"synthetic corresponding source; no native binary"
    files = {delivery.SOURCES: sha(source)}
    (bundle / delivery.SOURCES).write_bytes(source)
    if payload is not None:
        file = bundle / payload
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"synthetic non-executable supplement")
        files[payload] = sha(file.read_bytes())
    manifest = dict(schema=1, source_commit=COMMIT, bundled_ocr=True, files=files, **fields)
    raw = json.dumps(manifest).encode()
    (bundle / delivery.MANIFEST).write_bytes(raw)
    output = tmp_path / "published"

    def forbidden(*args, **kwargs):
        pytest.fail("A local-only supplement reached downstream bundle verification.")

    if route == "delivery":
        monkeypatch.setattr(delivery, "_trusted_verify", forbidden)
        call = lambda: delivery.create_delivery(bundle, COMMIT, output)
    else:
        receipt = dict(source_commit=COMMIT, bundle_manifest_sha256=sha(raw))
        (prepared / "setup-build.json").write_text(json.dumps(receipt), encoding="utf-8")
        monkeypatch.setattr(target.builder, "outside_repository", lambda p: Path(p).absolute())
        monkeypatch.setattr(target.builder.maintenance, "bundle", forbidden)
        call = lambda: target.create_update_target(prepared, COMMIT, output)

    with pytest.raises(ValueError, match=message):
        call()
    assert not output.exists()
    assert not list(tmp_path.glob(".carr-delivery-*"))
    assert not list(tmp_path.glob(".carr-managed-target-*"))
    assert (bundle / delivery.MANIFEST).read_bytes() == raw
    assert (bundle / delivery.SOURCES).read_bytes() == source
    if payload is not None:
        assert (bundle / payload).read_bytes() == b"synthetic non-executable supplement"


@pytest.mark.parametrize("fields", [{}, {"bundled_native_runtime": False}])
@pytest.mark.parametrize("path", ["runtime/python.exe", "native-runtime-extra/readme.txt",
                                  "docs/native-runtime/readme.txt", "README.txt"])
def test_gate_does_not_confuse_host_or_other_namespaces(fields, path):
    delivery._require_transferable_runtime_inventory(dict(files={path: "a" * 64}, **fields))


@pytest.mark.parametrize("path", ["audio/bin/ffmpeg.exe", "audio-runtime/bin/ffprobe.exe"])
def test_shared_gate_retains_audio_refusal(path):
    with pytest.raises(ValueError, match="Audio runtime distribution clearance"):
        delivery._require_transferable_runtime_inventory(dict(files={path: "a" * 64}))


@pytest.mark.parametrize("route", ["delivery", "update"])
@pytest.mark.parametrize("payload", [
    "wheelhouse/numpy-2.4.6-cp311-cp311-win_amd64.whl",
    "wheelhouse/numpy-2.3.5-cp311-cp311-win_amd64.whl",
    "wheelhouse/pypdfium2-5.13.0-py3-none-win_amd64.whl",
    "WheelHouse/NumPy-2.3.5-cp311-cp311-win_amd64.WHL",
    "nested/PYPDFIUM2-5.13.0-py3-none-win_amd64.whl",
])
@pytest.mark.parametrize("fields", [
    {},
    {"bundled_native_runtime": False, "redistribution_clearance": True},
])
def test_unreviewed_wheel_cannot_enter_transfer(tmp_path, monkeypatch, fields, payload, route):
    _assert_transfer_refusal(tmp_path, monkeypatch, fields, payload, route,
                             "NumPy/PDFium wheel distribution clearance")


@pytest.mark.parametrize("path", [
    "wheelhouse/universal_research_library-1.0-py3-none-any.whl",
    "wheelhouse/numpy_financial-1.0.0-py3-none-any.whl",
    "wheelhouse/pypdfium2_raw-1.0-py3-none-any.whl",
    "docs/numpy-2.3.5.txt",
])
def test_wheel_refusal_does_not_match_unrelated_filenames(path):
    delivery._require_transferable_runtime_inventory(dict(files={path: "a" * 64}))


@pytest.mark.parametrize("digest", [
    "1e254a00cdf42b1e4d5b3d68d33af63268d41340d8885df2ab6470f2e1500147",
    "a414504bef8945eae5f2d7cb7be2d4af77c5d1cb5e20b296c2c25b61dff2900c",
    "47dcca2a8d507b5fd24f94c3c9d48fb379430f097bc20f01beff6c963ffbcedb",
])
@pytest.mark.parametrize("path", ["wheelhouse/renamed-1.0-py3-none-any.whl", "docs/renamed.bin"])
def test_selected_uncleared_digest_cannot_be_renamed_for_transfer(digest, path):
    with pytest.raises(ValueError, match="NumPy/PDFium wheel distribution clearance"):
        delivery._require_transferable_runtime_inventory(dict(files={path: digest},
                                                               redistribution_clearance=True))
