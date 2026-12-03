"""Synthetic nonexecuted payloads exercise exact Windows product delivery gates."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packaging"))
spec = importlib.util.spec_from_file_location("resonance_product_test", ROOT / "packaging/resonance_product.py")
product = importlib.util.module_from_spec(spec)
spec.loader.exec_module(product)


@pytest.fixture
def prepared(tmp_path):
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    bundle, evidence, output = (tmp_path / name for name in ("core", "observed", "delivery"))
    bundle.mkdir()
    evidence.mkdir()
    names = (
        "install_windows.py", "Install.cmd", "ResearchLibrary.cmd", "CheckInstallation.cmd",
        "README.txt", "START_UK.txt", "ResearchLibrary.exe", "native-launcher-build.json",
        "runtime/python.exe", "ocr/tesseract.exe", "ocr/tessdata/eng.traineddata",
        "tools/native-setup/setup_local_native.py", "ocr-corresponding-source.tar",
        "wheelhouse/universal_research_library-1.0-py3-none-any.whl",
    )
    files = {name: b"Synthetic fixture: no supplied executable is run.\n" for name in names}
    files["install.lock"] = b"fixture==1.0 --hash=sha256:" + b"0" * 64 + b"\n"
    files.update({name: product.encoded({"synthetic": True}) for name in product.GENERATED_METADATA})
    for name, raw in files.items():
        path = bundle / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    manifest = dict(schema=1, source_commit=commit, target="Windows x64 / CPython 3.11",
                    bundled_python=True, bundled_ocr=True, bundled_launcher=True,
                    bundled_audio_runtime=False, bundled_model=False,
                    files={name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()})
    raw = product.encoded(manifest)
    (bundle / "bundle-manifest.json").write_bytes(raw)
    (evidence / "bundle-manifest.json").write_bytes(raw)
    for name in product.GENERATED_METADATA:
        target = evidence / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(files[name])
    receipt = dict(schema=1, status="PASS", platform="win32", source_commit=commit,
                   manifest_sha256=hashlib.sha256(raw).hexdigest(), dependency_count=55,
                   **{gate: "PASS" for gate in product.GATES})
    (evidence / "qualification.json").write_bytes(product.encoded(receipt))
    return bundle, evidence, commit, output


def change_observed(prepared, transform):
    _, evidence, _, _ = prepared
    manifest = json.loads((evidence / "bundle-manifest.json").read_bytes())
    transform(manifest)
    raw = product.encoded(manifest)
    (evidence / "bundle-manifest.json").write_bytes(raw)
    receipt = json.loads((evidence / "qualification.json").read_bytes())
    receipt["manifest_sha256"] = hashlib.sha256(raw).hexdigest()
    (evidence / "qualification.json").write_bytes(product.encoded(receipt))


def test_one_complete_archive_preserves_exact_source_and_original_core(prepared):
    bundle, evidence, commit, output = prepared
    before = {p.relative_to(bundle): p.read_bytes() for p in bundle.rglob("*") if p.is_file()}
    result = product.deliver(*prepared)
    archives = list(output.glob("*.zip"))
    assert len(archives) == 1
    assert result["archive"]["sha256"] == hashlib.sha256(archives[0].read_bytes()).hexdigest()
    with zipfile.ZipFile(archives[0]) as archive:
        assert set(archive.namelist()) == {"Universal-Research-Library/" + p.as_posix() for p in before}
        for path, data in before.items():
            assert archive.read("Universal-Research-Library/" + path.as_posix()) == data
    assert {p.relative_to(bundle): p.read_bytes() for p in bundle.rglob("*") if p.is_file()} == before
    assert (output / "windows-qualification.json").read_bytes() == (evidence / "qualification.json").read_bytes()
    assert not list(output.parent.glob("resonance-qualified-*"))


@pytest.mark.parametrize("gate", product.GATES)
@pytest.mark.parametrize("value", ["FAIL", None], ids=["failed", "absent"])
def test_any_missing_or_failed_installed_gate_refuses_output(prepared, gate, value):
    _, evidence, _, output = prepared
    receipt = json.loads((evidence / "qualification.json").read_bytes())
    if value is None:
        del receipt[gate]
    else:
        receipt[gate] = value
    (evidence / "qualification.json").write_bytes(product.encoded(receipt))
    with pytest.raises(ValueError, match="Every installed Windows gate"):
        product.deliver(*prepared)
    assert not output.exists()


@pytest.mark.parametrize(("field", "value"), [
    ("schema", True), ("platform", "linux"), ("source_commit", "f" * 40),
    ("manifest_sha256", "0" * 64), ("dependency_count", True), ("dependency_count", 54),
])
def test_receipt_identity_and_exact_profile_cannot_be_substituted(prepared, field, value):
    _, evidence, _, output = prepared
    receipt = json.loads((evidence / "qualification.json").read_bytes())
    receipt[field] = value
    (evidence / "qualification.json").write_bytes(product.encoded(receipt))
    with pytest.raises(ValueError, match="Every installed Windows gate"):
        product.deliver(*prepared)
    assert not output.exists()


@pytest.mark.parametrize("flag", ["bundled_native_runtime", "bundled_audio_runtime", "bundled_model"])
def test_receipt_does_not_authorize_restricted_payload(prepared, flag):
    change_observed(prepared, lambda manifest: manifest.update({flag: True}))
    with pytest.raises(ValueError, match="exclude owner-local"):
        product.deliver(*prepared)
    assert not prepared[3].exists()


@pytest.mark.parametrize("name", ["native-runtime/bin/msvcp140.dll", "audio-runtime/ffmpeg.exe"])
def test_hidden_restricted_layout_still_rejected(prepared, name):
    change_observed(prepared, lambda manifest: manifest["files"].update({name: "0" * 64}))
    with pytest.raises(ValueError):
        product.deliver(*prepared)
    assert not prepared[3].exists()


def test_executable_payload_cannot_be_adapted_to_another_windows_receipt(prepared):
    change_observed(prepared, lambda manifest: manifest["files"].update({"ResearchLibrary.exe": "0" * 64}))
    with pytest.raises(ValueError, match="Executable or other payload"):
        product.deliver(*prepared)
    assert not prepared[3].exists()


def test_only_equal_generated_json_newlines_can_be_reproduced(prepared):
    _, evidence, _, output = prepared
    name = product.GENERATED_METADATA[0]
    observed = (evidence / name).read_bytes().replace(b"\n", b"\r\n")
    (evidence / name).write_bytes(observed)
    change_observed(prepared, lambda manifest: manifest["files"].update({name: hashlib.sha256(observed).hexdigest()}))
    product.deliver(*prepared)
    with zipfile.ZipFile(next(output.glob("*.zip"))) as archive:
        assert archive.read("Universal-Research-Library/" + name) == observed


def test_generated_json_content_change_is_not_newline_adaptation(prepared):
    _, evidence, _, output = prepared
    name = product.GENERATED_METADATA[0]
    observed = product.encoded({"synthetic": False})
    (evidence / name).write_bytes(observed)
    change_observed(prepared, lambda manifest: manifest["files"].update({name: hashlib.sha256(observed).hexdigest()}))
    with pytest.raises(ValueError, match="Generated metadata differs"):
        product.deliver(*prepared)
    assert not output.exists()


def test_existing_delivery_never_replaced(prepared):
    output = prepared[3]
    output.mkdir()
    sentinel = output / "user-file.txt"
    sentinel.write_bytes(b"retain this exact file")
    with pytest.raises(ValueError, match="new outside delivery"):
        product.deliver(*prepared)
    assert sentinel.read_bytes() == b"retain this exact file"
