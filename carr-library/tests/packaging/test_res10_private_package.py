"""Real filesystem/ZIP delivery checks with explicitly synthetic, nonexecuted payloads."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("res10_private_package_test", ROOT / "packaging/res10_private_package.py")
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


def encoded(value):
    return (json.dumps(value, indent=2) + "\n").encode()


@pytest.fixture
def prepared(tmp_path):
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    bundle, evidence, output = (tmp_path / name for name in ("bundle", "evidence", "delivery"))
    bundle.mkdir()
    evidence.mkdir()
    files = {name: b"Synthetic non-executable fixture bytes.\n" for name in (
        "install_windows.py", "Install.cmd", "ResearchLibrary.cmd", "CheckInstallation.cmd", "README.txt",
        "runtime/python.exe", "ocr/tesseract.exe", "ocr/tessdata/eng.traineddata",
        "native-runtime/bin/msvcp140.dll", "native-runtime/bin/msvcp140_1.dll",
        "wheelhouse/universal_research_library-1.0-py3-none-any.whl", "ocr-corresponding-source.tar")}
    files["install.lock"] = b"fixture==1.0 --hash=sha256:" + b"0" * 64 + b"\n"
    files.update({name: encoded({"synthetic": True}) for name in package.METADATA})
    for name, data in files.items():
        path = bundle / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    manifest = dict(schema=1, source_commit=commit, target="Windows x64 / CPython 3.11",
                    bundled_python=True, bundled_ocr=True, bundled_native_runtime=True,
                    bundled_model=False, bundled_audio_runtime=False, bundled_launcher=False,
                    files={name: hashlib.sha256(data).hexdigest() for name, data in files.items()})
    (bundle / "bundle-manifest.json").write_bytes(encoded(manifest))
    observed = json.loads(json.dumps(manifest))
    for relative in package.METADATA:
        # Reproduce the existing builders' Windows newline translation only.
        data = files[relative].replace(b"\n", b"\r\n")
        path = evidence / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        observed["files"][relative] = hashlib.sha256(data).hexdigest()
    (evidence / "bundle-manifest.json").write_bytes(encoded(observed))
    receipt = dict(schema=1, status="PASS", platform="win32", source_commit=commit,
                   manifest_sha256=package.digest(evidence / "bundle-manifest.json"), full_dependency_count=55,
                   offline_install="PASS", production_native_checks="PASS", installed_contracts="PASS",
                   shipped_launchers="PASS", installed_desktop="PASS",
                   native_ocr_controls="PASS", installed_payload_integrity="PASS")
    (evidence / "qualification.json").write_bytes(encoded(receipt))
    return bundle, evidence, commit, output


def test_delivery_copies_exact_observed_bytes_without_mutating_inputs(prepared):
    bundle, evidence, commit, output = prepared
    before = {path.relative_to(bundle): path.read_bytes() for path in bundle.rglob("*") if path.is_file()}
    package.deliver(*prepared)
    assert {path.relative_to(bundle): path.read_bytes() for path in bundle.rglob("*") if path.is_file()} == before
    assert (output / "windows-qualification.json").read_bytes() == (evidence / "qualification.json").read_bytes()
    application = next(output.glob("*-Application-*.zip"))
    with zipfile.ZipFile(application) as archive:
        for relative in package.METADATA:
            assert archive.read("Universal-Research-Library/" + relative) == (evidence / relative).read_bytes()
        assert archive.read("Universal-Research-Library/bundle-manifest.json") == (evidence / "bundle-manifest.json").read_bytes()
    assert not list(output.parent.glob("res10-qualified-*"))


@pytest.mark.parametrize("gate", ["offline_install", "production_native_checks", "installed_contracts",
                                  "shipped_launchers", "installed_desktop", "native_ocr_controls",
                                  "installed_payload_integrity"])
@pytest.mark.parametrize("value", ["FAIL", None])
def test_missing_or_failed_windows_gate_refuses_delivery(prepared, gate, value):
    bundle, evidence, commit, output = prepared
    receipt = json.loads((evidence / "qualification.json").read_bytes())
    if value is None:
        del receipt[gate]
    else:
        receipt[gate] = value
    (evidence / "qualification.json").write_bytes(encoded(receipt))
    with pytest.raises(ValueError, match="successful Windows receipt"):
        package.deliver(*prepared)
    assert not output.exists()


@pytest.mark.parametrize("name", ["../outside", "ocr/../../outside", "C:/outside", "./outside"])
def test_manifest_paths_rejected_before_payload_access(prepared, name):
    bundle, evidence, commit, output = prepared
    manifest = json.loads((evidence / "bundle-manifest.json").read_bytes())
    manifest["files"][name] = "0" * 64
    (evidence / "bundle-manifest.json").write_bytes(encoded(manifest))
    with pytest.raises(ValueError, match="manifest path"):
        package.deliver(*prepared)
    assert not output.exists()


def test_symlinked_metadata_parent_refuses_without_writing_outside(prepared):
    bundle, evidence, commit, output = prepared
    outside = bundle.parent / "outside-ocr"
    (bundle / "ocr").rename(outside)
    (bundle / "ocr").symlink_to(outside, target_is_directory=True)
    original = (outside / "ocr-manifest.json").read_bytes()
    with pytest.raises(ValueError, match="linked bundle paths"):
        package.deliver(*prepared)
    assert (outside / "ocr-manifest.json").read_bytes() == original
    assert not output.exists()


def test_changed_executable_is_not_adapted_or_published(prepared):
    bundle, evidence, commit, output = prepared
    manifest = json.loads((evidence / "bundle-manifest.json").read_bytes())
    manifest["files"]["runtime/python.exe"] = hashlib.sha256(b"different bytes").hexdigest()
    (evidence / "bundle-manifest.json").write_bytes(encoded(manifest))
    receipt = json.loads((evidence / "qualification.json").read_bytes())
    receipt["manifest_sha256"] = package.digest(evidence / "bundle-manifest.json")
    (evidence / "qualification.json").write_bytes(encoded(receipt))
    with pytest.raises(ValueError, match="payload differs from Windows"):
        package.deliver(*prepared)
    assert not output.exists()
    assert not list(output.parent.glob("res10-qualified-*"))


def test_receipt_is_captured_before_private_archive_publication(prepared, monkeypatch):
    bundle, evidence, commit, output = prepared
    original = (evidence / "qualification.json").read_bytes()
    load = package.module
    delivery = load("create_delivery")
    create = delivery.create_delivery

    def mutate_after_validation(*args, **kwargs):
        (evidence / "qualification.json").write_bytes(b'{"status":"FAIL"}')
        return create(*args, **kwargs)

    monkeypatch.setattr(delivery, "create_delivery", mutate_after_validation)
    monkeypatch.setattr(package, "module", lambda name: delivery if name == "create_delivery" else load(name))
    package.deliver(*prepared)
    assert (output / "windows-qualification.json").read_bytes() == original
